# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE

"""End-to-end test: 5 prose-structure analyzers wired into the public detection API.

Exercises:
- ``AIPatternDetector.detect_patterns`` / ``generate_report`` (scripts/detect_ai_patterns.py)
- ``FusionEngine.detect`` (scripts/multi_detector.py)

The fixtures here are intentionally realistic (long enough to satisfy each
analyzer's minimum-sample guard) so the test fails loudly if a future refactor
short-circuits the prose-stage pipeline.
"""

import unittest

from scripts.analyzers import ANALYZERS, run_prose_analyzers
from scripts.detect_ai_patterns import AIPatternDetector, PROSE_ANALYZER_LABEL
from scripts.multi_detector import FusionEngine, StatisticalDetector


# All 5 dimension IDs that the rule_loader-side coverage table is supposed to
# produce. Keep in sync with docs/swarm-prose-analyzers.md.
EXPECTED_DIMENSIONS = {
    "uniform_sentence_length",
    "uniform_paragraph_length",
    "paragraph_edge_template_repeat",
    "paragraph_structure_uniformity",
    "chapter_template_repeat",
}


def _machine_like_text():
    """Build a deliberately AI-like text that should fire every analyzer.

    Strategy: every paragraph (body and chapter) is built from the *same*
    generator so the entire text is uniform in length, sentence distribution,
    lead prefix and structural fingerprint. The only way to keep all 5
    dimensions firing on a single fixture is to make the document literally
    identical across all its parallel parts.
    """
    # A sentence with a known number of CJK chars. Keep it identical everywhere
    # so sentence-length CV is exactly 0 within each paragraph.
    sentence = "通过分析验证进一步优化整体情况。"  # 13 CJK characters
    # A paragraph built from exactly 4 sentences of identical length.
    paragraph = sentence * 4  # 4 sentences, no tail punctuation for blending

    # 6 identical body paragraphs (uniform paragraph length + sentence length).
    body_paragraphs = [paragraph] * 6
    body = "\n\n".join(body_paragraphs)

    # 3 chapters that are byte-identical except for the chapter marker, so
    # dimension 8b fires after stripping the marker.
    chapter_intro = "本章介绍研究背景与意义"
    chapter_block = f"{chapter_intro}\n{paragraph}\n\n{paragraph}\n\n本章的对策与展望如下。"
    chapters = [
        f"第一章 {chapter_block}",
        f"第二章 {chapter_block}",
        f"第三章 {chapter_block}",
    ]

    return body + "\n\n" + "\n\n".join(chapters)


def _human_like_text():
    """Build a clean, well-varied text that should NOT trigger any dimension."""
    chapters = [
        "第一章 研究背景与意义\n\n"
        + "本章介绍研究背景与意义。本文以A公司为例，分析当前运营管理中存在的痛点和改进空间。本节按背景、动因、目标与全文章节安排分别说明。"
        + "\n\n更长的第一段，用以补足字数，使章节长度足够，使读起来有真实感。"
        ,
        "第二章 研究方法\n\n"
        + "本章将说明研究方法，包括数据来源、变量构造与回归模型。"
        + "在实证策略方面，我们采用面板数据，并以双向固定效应控制潜在的内生性。变量定义见下表。"
        ,
        "第三章 实证分析\n\n"
        + "本章进行实证分析。基准回归结果显示，核心解释变量在1%显著性水平下显著为正。"
        + "进一步加入控制变量后，结果稳健。当替换度量方式时，结论未发生方向性改变。"
        + "\n\n更深一层的分析是工具变量检验与稳健性测试。"
        ,
        "第四章 对策建议\n\n"
        + "本章给出对策与建议。具体包括三项可执行的对策：(1)完善考核机制；(2)强化培训；(3)优化流程。"
        + "\n\n本章的小结和展望段落。",
    ]
    return "\n\n".join(chapters)


class ProseAnalyzerE2ETest(unittest.TestCase):
    def test_all_five_analyzers_are_registered(self):
        # __init__.py exposes the 5 analyzer modules — make sure none were renamed accidentally.
        from scripts.analyzers import ANALYZERS
        ids = {m.ID for m in ANALYZERS}
        self.assertEqual(ids, EXPECTED_DIMENSIONS)
        for module in ANALYZERS:
            self.assertTrue(hasattr(module, "analyze"))

    def test_machine_like_text_triggers_every_dimension(self):
        report = run_prose_analyzers(_machine_like_text())
        fired = {issue.analyzer_id for issue in report.issues}
        # All five should fire at least once on the deliberately uniform fixture.
        missing = EXPECTED_DIMENSIONS - fired
        self.assertFalse(missing, f"analyzers that did not fire: {missing}")

    def test_human_like_text_is_clean(self):
        report = run_prose_analyzers(_human_like_text())
        self.assertEqual(report.issues, [], f"expected no issues, got {report.issues}")

    def test_ai_pattern_detector_surfaces_prose_issues(self):
        detector = AIPatternDetector()
        matches = detector.detect_patterns(_machine_like_text())
        # At least one match should be tagged with the prose-analyzer label and a
        # prose-analyzer dimension id.
        prose_matches = [m for m in matches if m.pattern_name == PROSE_ANALYZER_LABEL]
        self.assertTrue(prose_matches, "prose-analyzer issues did not surface via AIPatternDetector")
        fired = {m.pattern_type for m in prose_matches}
        # All 5 dimensions should appear at least once across the match list.
        missing = EXPECTED_DIMENSIONS - fired
        self.assertFalse(missing, f"AIPatternDetector missed dimensions: {missing}")

    def test_ai_pattern_detector_human_text_is_clean(self):
        detector = AIPatternDetector()
        matches = detector.detect_patterns(_human_like_text())
        prose_matches = [m for m in matches if m.pattern_name == PROSE_ANALYZER_LABEL]
        self.assertEqual(prose_matches, [], f"unexpected prose matches on clean text: {prose_matches}")

    def test_fusion_engine_surfaces_prose_features_and_issues(self):
        engine = FusionEngine()
        text = _machine_like_text()
        result = engine.detect(text)
        # Statistical features include the prose_* metrics.
        stat = next(r for r in result.method_results if r.method.value == "statistical")
        expected_metric = "prose_structure_uniform_runs"
        self.assertIn(expected_metric, stat.features)
        self.assertGreaterEqual(stat.features[expected_metric], 1.0)
        # Statistical issues include at least one of the 5 prose types.
        prose_types_present = {
            issue["type"]
            for issue in stat.issues
            if issue["type"] in EXPECTED_DIMENSIONS
        }
        self.assertTrue(prose_types_present, f"no prose types in stat issues: {stat.issues}")

    def test_report_metrics_include_prose_metrics(self):
        detector = AIPatternDetector()
        report = detector.generate_report(_machine_like_text(), detector.detect_patterns(_machine_like_text()))
        # New metrics block must include at least the 5 prose metrics.
        for key in ("sentence_cv", "paragraph_cv", "edge_repeat_runs", "structure_uniform_runs", "chapter_template_runs"):
            self.assertIn(key, report["metrics"], f"missing metric {key} in report")
        # AI score must be inflated by prose issues (high severity adds a lot).
        self.assertGreater(report["summary"]["ai_score"], 0)


if __name__ == "__main__":
    unittest.main()
