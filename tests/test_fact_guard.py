# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE

"""Unit tests for scripts/fact_guard.py (fact-anchor preservation gate)."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.fact_guard import compare_anchors, render_fact_check_markdown


ORIG = (
    "根据公司年报，A公司2023年员工流失率为25%，样本量N=120，提升12.5个百分点，"
    "结果未通过显著性检验[12]。张三(2020)指出流程需优化，见表1-1。"
)


class FactGuardTest(unittest.TestCase):
    def test_faithful_paraphrase_passes(self):
        good = "表1-1显示，依据公司2023年年报，A公司员工流失率为25%（N=120），虽提高12.5个百分点，但结果未通过显著性检验[12]。张三(2020)也提到流程优化。"
        r = compare_anchors(ORIG, good)
        self.assertTrue(r.passed, r.to_dict())
        self.assertEqual(r.anchor_stats["preservation_rate"], 1.0)

    def test_corruption_caught(self):
        bad = "A公司员工流失率降至15%，提升12.5个百分点，通过显著性检验。张三指出流程优化。"
        r = compare_anchors(ORIG, bad)
        self.assertFalse(r.passed)
        self.assertIn("25%", [m["value"] for m in r.missing])
        self.assertIn("15%", [a["value"] for a in r.added_numbers])
        self.assertTrue(r.polarity_alerts)
        md = render_fact_check_markdown(r)
        self.assertIn("❌", md)

    def test_author_year_context_invariance(self):
        o = "张三(2020)指出流程问题，李四等(2021)认为培训有效，王小明（2022）补充观点，见Smith(2019)。"
        r_ok = "正如前文整理与张三(2020)的判断一致，李四等(2021)的观点与Smith(2019)相近，王小明(2022)的补充也成立。"
        self.assertTrue(compare_anchors(o, r_ok).passed)
        r_bad = o.replace("张三(2020)", "（文献略）")
        rb = compare_anchors(o, r_bad)
        self.assertFalse(rb.passed)
        self.assertIn("张三(2020)", [m["value"] for m in rb.missing])

    def test_citations_and_figures_preserved(self):
        o = "已有研究支持这一判断[1][2]，具体分布见图1-1与表 2-3。"
        ok = compare_anchors(o, "具体分布见表2-3与图1-1，已有研究也支持该判断[1][2]。")
        self.assertTrue(ok.passed, ok.to_dict())
        bad = compare_anchors(o, "具体分布见图1-1。")
        self.assertFalse(bad.passed)
        self.assertTrue(any(m["kind"] == "citation" for m in bad.missing))

    def test_n_eq_equivalence_and_units(self):
        self.assertTrue(compare_anchors("样本量N=240，有效率96%。", "共回收240份有效问卷（N=240），有效率为96%。").passed)
        # Currency magnitude must not be conflated
        self.assertFalse(compare_anchors("预算20万元。", "预算20元。").passed)
        # Percent vs percentage point distinction
        self.assertFalse(compare_anchors("毛利率提升5个百分点。", "毛利率提升5%。").passed)

    def test_soft_counters_do_not_fail(self):
        r = compare_anchors("本文从3个方面分析，涉及6个部门。", "本文围绕几个维度展开，涉及6个部门。")
        self.assertTrue(r.passed, r.to_dict())
        self.assertTrue(any("小数字" in w for w in r.warnings))

    def test_cli_strict_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "o.txt").write_text(ORIG, encoding="utf-8")
            (d / "ok.txt").write_text(ORIG, encoding="utf-8")
            (d / "bad.txt").write_text("流失率变成15%。", encoding="utf-8")
            script = str(ROOT / "scripts" / "fact_guard.py")

            r_ok = subprocess.run([sys.executable, script, "--original", str(d / "o.txt"), "--revised", str(d / "ok.txt"), "--strict"], capture_output=True)
            self.assertEqual(r_ok.returncode, 0)
            r_bad = subprocess.run([sys.executable, script, "--original", str(d / "o.txt"), "--revised", str(d / "bad.txt"), "--strict"], capture_output=True)
            self.assertEqual(r_bad.returncode, 1)
            # Non-strict returns 0 but reports FAIL text
            r_loose = subprocess.run([sys.executable, script, "--original", str(d / "o.txt"), "--revised", str(d / "bad.txt")], capture_output=True, text=True)
            self.assertEqual(r_loose.returncode, 0)
            self.assertIn("FAIL", r_loose.stdout)


if __name__ == "__main__":
    unittest.main()
