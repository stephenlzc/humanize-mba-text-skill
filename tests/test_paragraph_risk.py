"""Tests for v2.1 paragraph-level rule-density ranking (paragraph_risk)."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.detect_ai_patterns import AIPatternDetector, format_markdown_report

DENSE = (
    "随着数字化转型的不断深入，企业面临着前所未有的机遇与挑战。因此，企业需要加强内部管理。"
    "综上所述，赋能抓手闭环能够显著提升组织韧性，具有重要的理论意义和实践价值。"
)
NATURAL = (
    "仓库的盘点差异主要出在两个环节：入库单未及时录入系统，退货件堆在月台超过三天才登记。"
    "我们抽查了2023年10月的126张单据，其中47张缺少复核人签字。"
)
CLEAN = "该车间共有四条装配线。"
TEXT = "\n\n".join([DENSE, NATURAL, CLEAN])


class ParagraphRiskTest(unittest.TestCase):
    def setUp(self):
        self.det = AIPatternDetector()
        self.report = self.det.generate_report(TEXT)

    def test_schema_version_is_2_2(self):
        self.assertEqual(self.report["schema_version"], "2.2")

    def test_paragraph_risk_structure_and_spans(self):
        pr = self.report["paragraph_risk"]
        self.assertEqual(len(pr), 3)
        for i, p in enumerate(pr, 1):
            self.assertEqual(p["index"], i)
            self.assertIn(p["density_level"], {"high", "medium", "low", "none"})
            self.assertIn(p["density_score"], range(0, 101))
            # char span must slice back to the exact paragraph text
            self.assertTrue(TEXT[p["char_start"]:p["char_end"]].startswith(p["preview"].rstrip("…")[:20]))
            self.assertGreaterEqual(p["line_start"], 1)
            self.assertLessEqual(p["line_start"], p["line_end"])

    def test_dense_paragraph_ranks_above_natural(self):
        pr = self.report["paragraph_risk"]
        self.assertGreater(pr[0]["density_score"], pr[1]["density_score"])
        self.assertGreater(pr[0]["issue_count"], 0)
        self.assertTrue(any(r["pattern_type"] for r in pr[0]["top_rules"]))
        self.assertEqual(pr[2]["density_score"], 0.0)
        self.assertEqual(pr[2]["issue_count"], 0)

    def test_counts_match_expression_regex_matches_only(self):
        # v2.5: paragraph_risk is built from expression (non-formatting) regex matches only.
        regex_ids = set(self.det.patterns.keys())
        expr_ids = regex_ids - set(self.det.formatting_ids)
        regex_count = sum(1 for m in self.report["matches"] if m["pattern_type"] in expr_ids)
        self.assertEqual(sum(p["issue_count"] for p in self.report["paragraph_risk"]), regex_count)

    def test_summary_consistent(self):
        s = self.report["paragraph_risk_summary"]
        pr = self.report["paragraph_risk"]
        self.assertEqual(s["total_paragraphs"], len(pr))
        self.assertEqual(s["flagged_paragraphs"], sum(1 for p in pr if p["density_score"] > 0))
        self.assertEqual(s["highest_score"], max(p["density_score"] for p in pr))
        self.assertIn("不是知网", s["note"])

    def test_markdown_contains_paragraph_ranking_table(self):
        md = format_markdown_report(self.report)
        self.assertIn("段落级规则密度排行（Top 10）", md)
        self.assertIn("| 段落 | 行范围 | 密度分 | 命中 | 主要规则 | 段落预览 |", md)
        self.assertIn("不是知网/维普的检测结果", md)

    def test_empty_text_is_safe(self):
        rep = self.det.generate_report("")
        self.assertEqual(rep["paragraph_risk"], [])
        self.assertEqual(rep["paragraph_risk_summary"]["total_paragraphs"], 0)
        self.assertEqual(rep["paragraph_risk_summary"]["highest_score"], 0.0)


if __name__ == "__main__":
    unittest.main()
