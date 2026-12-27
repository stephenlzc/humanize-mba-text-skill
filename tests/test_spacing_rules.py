"""Spacing rules required by the user's thesis format:
no spaces around numbers / English words / citations / figure numbers in mixed
Chinese context, and no spaces around statistical operators (M = 3.263 -> M=3.263).
Normal spaces *inside* English prose are preserved.
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.detect_ai_patterns import AIPatternDetector
from scripts.feedback_generator import FeedbackGenerator
from scripts.rule_loader import load_rules

ZH = (
    "（压减率 92.14%），线上学科类机构由 263 个压减至 34 个（压减率 87.07%）；至 2022 年 9 月，"
    "线下学科类机构压减比例进一步达 95.6%、线上达 87.1%[48]。在薪酬基准方面，2024 年教育行业年平均工资为 "
    "60,719 元（2023 年为 55,775 元，名义增长 8.9%），低于同期全国均值（69,476 元）。"
    "2024 年中国企业员工整体离职率为 15.3%（2023 年为 16.6%）[50]。在此背景下，为 ZS 公司提供参考。"
    "满意度（M = 3.263），保留意愿（M = 3.482）；并见 图 1-1 与 表 2-3，见 [48] 与 [49]。"
)
EN = (
    "appraisal rule clarity (M = 3.263), empowerment and backbone engagement (M = 3.282), "
    "p < 0.05, N = 120, and SD = 1.02."
)


class SpacingRulesTest(unittest.TestCase):
    def setUp(self):
        self.det = AIPatternDetector()
        self.fg = FeedbackGenerator()

    def _spacing_matches(self, text):
        rep = self.det.generate_report(text)
        return rep, [m for m in rep["matches"] if m["pattern_type"] in ("mixed_spacing", "stat_symbol_spacing")]

    def _apply(self, text):
        rep = self.det.generate_report(text)
        fb = self.fg.generate_feedback(rep, text)
        fixed, applied = self.fg.apply_auto_fixes(text, fb["modifications"])
        return fixed, applied

    def test_rules_registered_and_rule_depth_ok(self):
        rules = load_rules()
        ids = {c["id"] for c in rules["categories"]}
        self.assertIn("mixed_spacing", ids)
        self.assertIn("stat_symbol_spacing", ids)
        self.assertEqual(len(rules["categories"]), 67)
        cat = next(c for c in rules["categories"] if c["id"] == "stat_symbol_spacing")
        self.assertGreaterEqual(len(cat["examples"]), 2)
        self.assertGreaterEqual(len(cat["false_positive_notes"]), 2)

    def test_mixed_spacing_detects_screenshot_cases(self):
        _, ms = self._spacing_matches(ZH)
        contents = {m["content"] for m in ms}
        for expected in ("2022 年", "达 95.6%", "55,775 元", "为 ZS", "图 1-1", "表 2-3", "见 [48]", "[48] 与", "见 图"):
            self.assertIn(expected, contents, f"mixed_spacing should flag {expected!r}")
        # no duplicate matches for same space (e.g. "[48] 与" vs "] 与")
        self.assertNotIn("] 与", contents)

    def test_mixed_spacing_autofix_removes_all_chinese_ascii_spaces(self):
        fixed, _ = self._apply(ZH)
        for expected in (
            "（压减率92.14%）", "由263个压减至34个", "至2022年9月", "达95.6%", "达87.1%[48]",
            "2024年教育行业年平均工资为60,719元", "2023年为55,775元", "名义增长8.9%",
            "69,476元", "15.3%（2023年为16.6%）[50]", "为ZS公司提供参考",
            "满意度（M=3.263）", "保留意愿（M=3.482）", "并见图1-1与表2-3，见[48]与[49]",
        ):
            self.assertIn(expected, fixed, f"autofix should produce {expected!r}")
        # nothing left that looks like CJK<->alnum spacing on the same line
        import re
        leftovers = re.findall(r"[\u4e00-\u9fff] +[A-Za-z0-9]|[A-Za-z0-9] +[\u4e00-\u9fff]", fixed)
        self.assertEqual(leftovers, [], f"leftover CJK-ASCII spaces: {leftovers}")

    def test_stat_symbol_spacing_detected_and_fixed(self):
        rep, ms = self._spacing_matches(ZH)
        stat = [m for m in ms if m["pattern_type"] == "stat_symbol_spacing"]
        # exactly two occurrences (M = 3.263 and M = 3.482), no duplicate matches
        self.assertEqual(len(stat), 2)
        self.assertEqual(stat[0]["suggestion"], "删除统计符号两侧空格（如 M=3.263、p<0.05、N=120）")
        fixed, _ = self._apply(ZH)
        self.assertNotIn("M = ", fixed)
        self.assertNotIn("M= ", fixed)

    def test_english_abstract_operators_compacted_but_word_spaces_kept(self):
        _, ms = self._spacing_matches(EN)
        stat = [m for m in ms if m["pattern_type"] == "stat_symbol_spacing"]
        self.assertEqual(len(stat), 5)  # M=, M=, <, =, = (each once)
        fixed, _ = self._apply(EN)
        self.assertIn("appraisal rule clarity (M=3.263), empowerment and backbone engagement (M=3.282)", fixed)
        self.assertIn("p<0.05, N=120, and SD=1.02.", fixed)
        # English word spaces untouched; no whole-text squashing
        self.assertIn("appraisal rule clarity", fixed)

    def test_autofix_is_fact_safe(self):
        fixed, _ = self._apply(ZH)
        from scripts.fact_guard import compare_anchors
        self.assertTrue(compare_anchors(ZH, fixed).passed)


if __name__ == "__main__":
    unittest.main()
