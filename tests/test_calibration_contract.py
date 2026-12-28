# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE

"""Contract tests for the original 21-paper human-corpus calibration (TNR >= 80% at 95% CI)."""

import importlib.util
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.detect_ai_patterns import (  # noqa: E402
    AI_SCORE_HIGH_THRESHOLD,
    AI_SCORE_MEDIUM_THRESHOLD,
    AIPatternDetector,
)
from scripts.feedback_generator import _risk_from_score  # noqa: E402
from scripts.multi_detector import generate_modification_plan  # noqa: E402

CALIBRATION = json.loads(
    (ROOT / "evals" / "human_corpus_calibration.json").read_text(encoding="utf-8")
)

_CALIB_SPEC = importlib.util.spec_from_file_location(
    "human_corpus_calibration", ROOT / "evals" / "human_corpus_calibration.py"
)
assert _CALIB_SPEC and _CALIB_SPEC.loader
_Calib = importlib.util.module_from_spec(_CALIB_SPEC)
_CALIB_SPEC.loader.exec_module(_Calib)


class CalibrationContractTest(unittest.TestCase):
    def setUp(self):
        self.detector = AIPatternDetector()
        self.results = CALIBRATION["results"]

    def test_calibration_meets_target_at_95_percent_ci(self):
        r = self.results
        self.assertEqual(CALIBRATION["tool_version"], "2.6.0")
        self.assertEqual(CALIBRATION["detector_schema_version"], "2.2")
        self.assertEqual(r["n_total"], 31)
        # 只有高质量提取文本进入阴性校准集：21 篇入选，10 篇 OCR/乱码被排除
        self.assertEqual(r["n_high_quality"], 21)
        self.assertEqual(r["n_excluded"], 10)
        self.assertEqual(r["true_negative_count"], 21)
        self.assertEqual(r["true_negative_rate"], 1.0)
        self.assertGreaterEqual(r["wilson_95ci"]["lower"], 0.80)
        self.assertLessEqual(r["wilson_95ci"]["upper"], 1.0)
        self.assertTrue(r["meets_target"])

    def test_thresholds_match_runtime_constants(self):
        thresholds = CALIBRATION["score_definition"]["thresholds"]
        self.assertEqual(AI_SCORE_HIGH_THRESHOLD, 25.0)
        self.assertEqual(AI_SCORE_MEDIUM_THRESHOLD, 15.0)
        self.assertEqual(thresholds["high"], AI_SCORE_HIGH_THRESHOLD)
        self.assertEqual(thresholds["medium"], AI_SCORE_MEDIUM_THRESHOLD)
        human_max = max(r["ai_score"] for r in CALIBRATION["rows"] if r["included"])
        self.assertLess(human_max, AI_SCORE_MEDIUM_THRESHOLD)
        self.assertLess(human_max, AI_SCORE_HIGH_THRESHOLD)

    def test_included_rows_are_negative_and_excluded_have_reasons(self):
        rows = CALIBRATION["rows"]
        self.assertEqual(len(rows), 31)
        hq = [r for r in rows if r["included"]]
        excluded = [r for r in rows if not r["included"]]
        self.assertEqual(len(hq), 21)
        self.assertEqual(len(excluded), 10)
        for r in hq:
            self.assertEqual(r["exclusion_reasons"], [])
            self.assertLess(r["ai_score"], AI_SCORE_HIGH_THRESHOLD)
        for r in excluded:
            self.assertTrue(r["exclusion_reasons"], r["file"])
        # The calibration JSON stores only file names/scores/metrics, never thesis text.
        for r in rows:
            for key in ("text", "body", "prose", "content"):
                self.assertNotIn(key, r)

    def test_all_rules_with_formatting_still_has_more_false_positives(self):
        legacy = self.results["legacy_all_rules"]
        self.assertEqual(legacy["high_threshold"], 70.0)
        self.assertEqual(legacy["false_positive_count"], 3)
        self.assertEqual(legacy["true_negative_count"], 18)
        self.assertGreater(legacy["false_positive_count"], 0)
        self.assertLess(legacy["true_negative_rate"], self.results["true_negative_rate"])
        self.assertLess(legacy["wilson_95ci"]["lower"], self.results["wilson_95ci"]["lower"])

    def test_formatting_is_reported_separately_from_ai_score(self):
        text = "中国经济 40 年增长 10 %，企业利润 8 亿元。"
        s = self.detector.generate_report(text)["summary"]
        self.assertGreater(s["format_score"], 0.0)
        self.assertLess(s["ai_score"], AI_SCORE_MEDIUM_THRESHOLD)
        self.assertLessEqual(s["ai_score"], AI_SCORE_HIGH_THRESHOLD)
        self.assertGreater(s["format_score"], s["ai_score"])
        # ai_score_all_rules keeps the legacy all-rule score for comparison.
        self.assertGreaterEqual(s["ai_score_all_rules"], s["ai_score"])
        self.assertEqual(s["risk_level"], "low")
        self.assertEqual(s["expression_issue_count"], 0)
        self.assertGreater(s["format_issue_count"], 0)

    def test_eval_samples_separate_at_calibrated_thresholds(self):
        samples = CALIBRATION["evaluation_samples"]
        natural = samples["natural_scores"]
        template = samples["template_scores"]
        self.assertTrue(all(s < AI_SCORE_HIGH_THRESHOLD for s in natural), natural)
        self.assertLess(sum(natural) / len(natural), AI_SCORE_MEDIUM_THRESHOLD)
        self.assertTrue(all(s >= AI_SCORE_HIGH_THRESHOLD for s in template), template)

    def test_cleaner_strips_toc_headers_page_numbers_and_references(self):
        raw = "\n".join(
            [
                "中文摘要",
                "",
                "这是摘要正文。",
                "",
                "目 录",
                "",
                "第一章 绪论 ................ 1",
                "",
                "第二章 文献综述 ............ 5",
                "",
                "参考文献 .................... 9",
                "",
                "第一章 绪论",
                "",
                "页眉固定文字",
                "",
                "这是正文第一段，",
                "跨行内容继续。",
                "",
                "2",
                "",
                "页眉固定文字",
                "",
                "这是正文第二段。",
                "",
                "3",
                "",
                "页眉固定文字",
                "",
                "这是正文第三段。",
                "",
                "页眉固定文字",
                "",
                "这是正文第四段。",
                "",
                "页眉固定文字",
                "",
                "参考文献",
                "",
                "[1] 张三. 测试文献[J]. 2020.",
            ]
        )
        body, prose, info = _Calib.clean_thesis_text(raw)
        self.assertIn("这是摘要正文。", body)
        self.assertIn("跨行内容继续。", body)
        self.assertNotIn("参考文献", body)
        self.assertNotIn("测试文献", body)
        self.assertNotIn("目 录", body)
        self.assertNotIn("页眉固定文字", body)
        self.assertNotIn("第一章 绪论 ........", body)
        self.assertEqual(info["end_line"] > info["start_line"] >= 0, True)
        self.assertIn("这是正文第一段", prose)

    def test_wilson_interval_known_values(self):
        w21 = _Calib.wilson_interval(21, 21)
        self.assertAlmostEqual(w21["lower"], 0.8454, places=4)
        self.assertEqual(w21["upper"], 1.0)
        legacy = _Calib.wilson_interval(16, 21)
        self.assertAlmostEqual(legacy["lower"], 0.5491, places=4)
        self.assertAlmostEqual(legacy["upper"], 0.8937, places=4)
        self.assertLess(legacy["lower"], 0.80)

    def test_compat_risk_thresholds_follow_calibration(self):
        self.assertEqual(_risk_from_score(25.0), "high")
        self.assertEqual(_risk_from_score(24.9), "medium")
        self.assertEqual(_risk_from_score(15.0), "medium")
        self.assertEqual(_risk_from_score(14.9), "low")
        # generate_modification_plan must agree with the same thresholds.
        class FakeFusion:
            final_probability = 0.25
            priority_fixes = []
            modify_plan = []
            mba_suggestions = []

            def __init__(self, p):
                self.final_probability = p

        self.assertEqual(generate_modification_plan(FakeFusion(0.25), "x")["risk_level"], "high")
        self.assertEqual(generate_modification_plan(FakeFusion(0.24), "x")["risk_level"], "medium")
        self.assertEqual(generate_modification_plan(FakeFusion(0.15), "x")["risk_level"], "medium")
        self.assertEqual(generate_modification_plan(FakeFusion(0.14), "x")["risk_level"], "low")


if __name__ == "__main__":
    unittest.main()
