# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE

"""Unit tests for the detect_compare before/after comparison CLI."""

import tempfile
import unittest
from pathlib import Path

from scripts.detect_compare import render_comparison_markdown
from scripts.detect_ai_patterns import AIPatternDetector
from scripts.analyzers.sentence_length import analyze as analyze_sentence_length


class DetectCompareTest(unittest.TestCase):
    def _before_text(self):
        text = "第一章 绪论\n\n"
        text += "。".join(["本文针对当前企业数字化转型问题进行了深入研究"] * 4) + "。\n\n"
        text += "第二章 文献综述\n\n"
        text += "。".join(["现有研究主要从该视角展开相关分析"] * 4) + "。\n\n"
        text += "第三章 案例分析\n\n"
        text += "。".join(["该公司在转型过程中采取了多项有效措施"] * 4) + "。\n"
        return text

    def _after_text(self):
        text = "第一章 绪论\n\n"
        text += "本文聚焦 A 公司排产与执行脱节的问题。" + "问题并非缺系统，而是数据在车间层断流。" + "研究价值在于把这一实操困境拉回理论讨论。" + "后文将按案例、机制与对策展开。\n\n"
        text += "第二章 文献综述\n\n"
        text += "张三（2019）从资源基础观出发，认为技术投入本身不构成优势。" + "李四（2021）则指出，中小企业的转型失败常源于对现场流程的忽视。" + "王五（2022）发现，绩效差异更多来自中层管理者的数据使用习惯。" + "本章将以上述研究为对话对象。\n\n"
        text += "第三章 案例分析\n\n"
        text += "A 公司成立于 2010 年，主营机械零部件。" + "2020 年上 MES 系统时，初衷很简单：解决排产与执行的断层。" + "一年后，装配线数据实时率从 12% 提升到 78%。" + "但机加班组仍依赖纸质流转单，形成反差。\n"
        return text

    def test_comparison_markdown_contains_summary_table(self):
        detector = AIPatternDetector()
        before_text = self._before_text()
        after_text = self._after_text()
        before_report = detector.generate_report(before_text, detector.detect_patterns(before_text))
        after_report = detector.generate_report(after_text, detector.detect_patterns(after_text))
        before_cv = analyze_sentence_length(before_text, language="zh").metrics
        after_cv = analyze_sentence_length(after_text, language="zh").metrics

        markdown = render_comparison_markdown(
            before_report, after_report, before_cv, after_cv, "before.txt", "after.txt"
        )
        self.assertIn("# AI 写作特征改写对比报告", markdown)
        self.assertIn("| 指标 | 改写前 | 改写后 | 变化 |", markdown)
        self.assertIn("整体句长 CV", markdown)
        self.assertIn("Uniform 段落占比", markdown)

    def test_comparison_markdown_contains_cv_distributions(self):
        detector = AIPatternDetector()
        before_text = self._before_text()
        after_text = self._after_text()
        before_report = detector.generate_report(before_text, detector.detect_patterns(before_text))
        after_report = detector.generate_report(after_text, detector.detect_patterns(after_text))
        before_cv = analyze_sentence_length(before_text, language="zh").metrics
        after_cv = analyze_sentence_length(after_text, language="zh").metrics

        markdown = render_comparison_markdown(
            before_report, after_report, before_cv, after_cv, "before.txt", "after.txt"
        )
        self.assertIn("## 改写前 CV 分布", markdown)
        self.assertIn("## 改写后 CV 分布", markdown)
        self.assertIn("## 改写前 Uniform 段落", markdown)
        self.assertIn("## 改写后 Uniform 段落", markdown)
        self.assertIn("## 章节 CV 对比", markdown)

    def test_main_cli_runs_and_outputs_markdown(self):
        with tempfile.TemporaryDirectory() as tmp:
            before_path = Path(tmp) / "before.txt"
            after_path = Path(tmp) / "after.txt"
            output_path = Path(tmp) / "compare.md"
            before_path.write_text(self._before_text(), encoding="utf-8")
            after_path.write_text(self._after_text(), encoding="utf-8")

            from scripts import detect_compare

            import sys
            original_argv = sys.argv
            try:
                sys.argv = [
                    "detect_compare.py",
                    str(before_path),
                    str(after_path),
                    "--output",
                    str(output_path),
                ]
                rc = detect_compare.main()
            finally:
                sys.argv = original_argv

            self.assertEqual(rc, 0)
            self.assertTrue(output_path.exists())
            content = output_path.read_text(encoding="utf-8")
            self.assertIn("AI 写作特征改写对比报告", content)
            self.assertIn("章节 CV 对比", content)


if __name__ == "__main__":
    unittest.main()
