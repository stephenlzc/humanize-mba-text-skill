# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE

"""Pin the ``high_risk_annotations[]`` field added to the detection report.

Four contracts:
  1. The field is present, sorted high→low severity, and every entry has the
     documented schema.
  2. Multiple rules hitting the same sentence merge into one annotation.
  3. ``before_after_example`` is populated when a TOML example exists for the
     triggering rule.
  4. The existing ``modify_plan`` schema is unchanged (backward-compat).
"""

from __future__ import annotations

import unittest

from scripts.analyzers._types import AnalyzerIssue
from scripts.analyzers.high_risk_annotator import (
    HighRiskAnnotation,
    TriggeredRule,
    bucket_issues_by_sentence,
    bucket_matches_by_sentence,
    build_annotations,
    compute_sentence_spans,
)
from scripts.detect_ai_patterns import AIPatternDetector
from scripts.rule_loader import load_rules


REQUIRED_ANNOTATION_FIELDS = {
    "sentence_index",
    "char_offset_start",
    "char_offset_end",
    "sentence_text",
    "line_number",
    "severity",
    "triggered_rules",
    "rewrite_template",
    "recommended_replacements",
}


class FakeMatch:
    """Duck-typed stand-in for ``PatternMatch`` (matches expose line_number)."""

    def __init__(self, line_number, pattern_type, pattern_name, content, severity):
        self.line_number = line_number
        self.pattern_type = pattern_type
        self.pattern_name = pattern_name
        self.content = content
        self.severity = severity


class HighRiskAnnotationsSurfaceTest(unittest.TestCase):
    def test_field_present_sorted_high_to_low(self) -> None:
        text = (
            "本研究以 XYZ 公司为案例，分析当前运营管理中存在的痛点和改进空间。\n\n"
            "数字化转型赋能业务创新，打通数据闭环，形成组合拳。\n\n"
            "客户满意度提升20%。\n\n"
        )
        detector = AIPatternDetector()
        matches = detector.detect_patterns(text)
        report = detector.generate_report(text, matches)
        self.assertIn("high_risk_annotations", report)
        anns = report["high_risk_annotations"]
        self.assertIsInstance(anns, list)

        # Sort invariant: severity rank non-decreasing; within same severity
        # char_offset_start non-decreasing.
        rank = {"high": 0, "medium": 1, "low": 2}
        prev_rank = -1
        prev_offset = -1
        for entry in anns:
            self.assertLessEqual(rank.get(entry["severity"], 3), 2)
            self.assertGreaterEqual(rank.get(entry["severity"], 3), 0)
            cur_rank = rank.get(entry["severity"], 3)
            if cur_rank == prev_rank:
                self.assertGreaterEqual(entry["char_offset_start"], prev_offset)
            else:
                self.assertGreater(cur_rank, prev_rank)
            prev_rank = cur_rank
            prev_offset = entry["char_offset_start"]

        # Schema completeness.
        for entry in anns:
            missing = REQUIRED_ANNOTATION_FIELDS - set(entry.keys())
            self.assertFalse(missing, f"missing fields: {missing}")
            self.assertIsInstance(entry["triggered_rules"], list)
            self.assertGreater(len(entry["triggered_rules"]), 0)
            for tr in entry["triggered_rules"]:
                self.assertIn("rule_id", tr)
                self.assertIn("evidence", tr)
                self.assertIn("severity", tr)
                bae = tr.get("before_after_example")
                if bae is not None:
                    self.assertIn("before", bae)
                    self.assertIn("after", bae)


class SentenceMergeTest(unittest.TestCase):
    def test_two_rules_same_sentence_yield_one_annotation(self) -> None:
        text = (
            "本研究以 XYZ 公司为案例，分析当前运营管理中存在的痛点和改进空间。\n\n"
            "数字化转型赋能业务创新，打通数据闭环，形成组合拳。\n\n"
        )
        detector = AIPatternDetector()
        rules = detector.rules
        regex_matches = detector.detect_patterns(text)

        injected_issue = AnalyzerIssue(
            analyzer_id="chain_three_part_rule",
            severity="high",
            confidence=0.9,
            location="global",
            evidence="赋能业务创新，打通数据闭环",
            suggestion="拆解三段式",
        )
        spans = compute_sentence_spans(text)
        regex_buckets = bucket_matches_by_sentence(regex_matches, spans)
        issue_buckets = bucket_issues_by_sentence([injected_issue], spans)

        # The second sentence is the merge point.
        merged_idxs = set(regex_buckets) | set(issue_buckets)
        self.assertIn(1, merged_idxs)

        annotations = build_annotations(
            text=text,
            matches=regex_matches,
            prose_issues=[],
            chain_issues=[injected_issue],
            rules=rules,
        )
        merged = [
            a for a in annotations
            if "赋能业务创新" in a.to_dict()["sentence_text"]
        ]
        self.assertEqual(len(merged), 1)
        entry = merged[0].to_dict()
        rule_ids = {tr["rule_id"] for tr in entry["triggered_rules"]}
        self.assertIn("ai_buzzwords", rule_ids)
        self.assertIn("chain_three_part_rule", rule_ids)


class BeforeAfterExampleTest(unittest.TestCase):
    def test_ai_buzzwords_annotation_carries_example(self) -> None:
        text = (
            "数字化转型赋能业务创新，形成从生产到服务的完整闭环。\n\n"
            "本章介绍研究背景。"
        )
        detector = AIPatternDetector()
        matches = detector.detect_patterns(text)
        report = detector.generate_report(text, matches)
        anns = [
            a for a in report["high_risk_annotations"]
            if any(tr["rule_id"] == "ai_buzzwords" for tr in a["triggered_rules"])
        ]
        self.assertTrue(anns, "no annotation fired ai_buzzwords on the fixture")
        bae = next(
            (
                tr["before_after_example"]
                for a in anns
                for tr in a["triggered_rules"]
                if tr["rule_id"] == "ai_buzzwords"
            ),
            None,
        )
        self.assertIsNotNone(bae, "ai_buzzwords rule missing before_after_example")
        self.assertIn("before", bae)
        self.assertIn("after", bae)
        self.assertIn("赋能", bae["before"])

    def test_vague_attribution_annotation_carries_example(self) -> None:
        text = "有研究表明，企业文化对组织绩效具有重要影响。"
        detector = AIPatternDetector()
        matches = detector.detect_patterns(text)
        report = detector.generate_report(text, matches)
        anns = [
            a for a in report["high_risk_annotations"]
            if any(tr["rule_id"] == "vague_attribution" for tr in a["triggered_rules"])
        ]
        self.assertTrue(anns, "no annotation fired vague_attribution")
        bae = next(
            (
                tr["before_after_example"]
                for a in anns
                for tr in a["triggered_rules"]
                if tr["rule_id"] == "vague_attribution"
            ),
            None,
        )
        self.assertIsNotNone(bae, "vague_attribution rule missing before_after_example")


class ModifyPlanShapeUnchangedTest(unittest.TestCase):
    def test_modify_plan_keys_and_types_preserved(self) -> None:
        text = (
            "本章针对 XYZ 公司问题展开。首先介绍背景。其次分析问题。最后给出对策。"
            "\n\n数字化转型赋能业务创新，形成完整闭环。\n\n"
        )
        detector = AIPatternDetector()
        matches = detector.detect_patterns(text)
        report = detector.generate_report(text, matches)
        self.assertIn("modify_plan", report)
        for entry in report["modify_plan"]:
            self.assertIn("analyzer_id", entry)
            self.assertIn("rewrite_template", entry)
            self.assertIn("recommended_replacements", entry)
            self.assertIsInstance(entry["target_word_count_range"], list)
            self.assertEqual(len(entry["target_word_count_range"]), 2)
        # Additive before_after_example is allowed.
        for entry in report["modify_plan"]:
            self.assertIn("before_after_example", entry)
            self.assertTrue(
                entry["before_after_example"] is None
                or isinstance(entry["before_after_example"], dict)
            )


class SpanAndBucketUnitTest(unittest.TestCase):
    def test_compute_sentence_spans_skips_empty_fragments(self) -> None:
        # "。。赋能。。闭环。第二句。"
        # - leading "。。" : empty fragments, dropped
        # - "赋能" then "。。" : "赋能。" is one sentence (terminator is the
        #   first of the trailing "。。")
        # - "。" alone : empty, dropped
        # - "闭环。" : one sentence
        # - "第二句。" : one sentence
        spans = compute_sentence_spans("。。赋能。。闭环。第二句。")
        self.assertEqual(len(spans), 3)
        self.assertIn("赋能", spans[0][3])
        self.assertIn("闭环", spans[1][3])
        self.assertIn("第二句", spans[2][3])

    def test_compute_sentence_spans_tail_without_terminator(self) -> None:
        spans2 = compute_sentence_spans("没有终止符")
        self.assertEqual(len(spans2), 1)

    def test_line_number_matches_split_newline_counting(self) -> None:
        # The detector counts lines via text.split("\n") (line 1, 2, 3...).
        # Our span line_number must agree with that scheme for regex matches
        # to bucket correctly.
        text = "本研究以 XYZ 公司为案例，分析痛点和改进空间。\n\n赋能业务创新。\n\n"
        spans = compute_sentence_spans(text)
        self.assertEqual(spans[0][0], 1)
        self.assertEqual(spans[1][0], 3)

    def test_bucket_matches_handles_line_zero(self) -> None:
        spans = compute_sentence_spans("赋能业务。")
        # line_number == 0 should be skipped silently.
        buckets = bucket_matches_by_sentence(
            [FakeMatch(0, "x", "x", "x", "low")], spans
        )
        self.assertEqual(buckets, {})


if __name__ == "__main__":
    unittest.main()