# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE

"""Unit tests for the CV report renderer."""

import unittest

from scripts.analyzers.sentence_length import analyze
from scripts.analyzers.cv_report import render_markdown


class CVReportRendererTest(unittest.TestCase):
    def _sample_text(self):
        text = "第一章 绪论\n\n"
        text += "。".join(["这是一个测试句子用于查看长度"] * 5) + "。\n\n"
        text += "。".join(
            [
                "这是一个相对较长的句子用来增加变异程度",
                "短句",
                "另一个长度中等的句子在这里",
            ]
        ) + "。\n\n"
        text += "第二章 文献综述\n\n"
        text += "。".join(["这是另一个测试句子用于查看长度"] * 4) + "。\n\n"
        text += "。".join(
            [
                "较长一点的句子内容更丰富一些",
                "短",
                "中等长度的句子",
            ]
            * 2
        ) + "。\n"
        return text

    def test_report_contains_all_five_sections(self):
        report = analyze(self._sample_text(), language="zh")
        markdown = render_markdown(report.metrics)
        self.assertIn("## 整体统计", markdown)
        self.assertIn("## CV 分布", markdown)
        self.assertIn("## Uniform 段落详情", markdown)
        self.assertIn("## 章节汇总", markdown)
        self.assertIn("## 句长分布", markdown)

    def test_overall_statistics_show_counts(self):
        report = analyze(self._sample_text(), language="zh")
        markdown = render_markdown(report.metrics)
        self.assertIn("分析段落数", markdown)
        self.assertIn("分析句子数", markdown)
        self.assertIn("整体句长 CV", markdown)
        self.assertIn("Uniform 段落占比", markdown)

    def test_cv_distribution_has_text_bars(self):
        report = analyze(self._sample_text(), language="zh")
        markdown = render_markdown(report.metrics)
        self.assertIn("< 0.20 非常均匀", markdown)
        self.assertIn("0.45-0.65 健康", markdown)
        # Text bar character should appear when there are flagged paragraphs.
        self.assertIn("█", markdown)

    def test_uniform_paragraphs_listed(self):
        report = analyze(self._sample_text(), language="zh")
        markdown = render_markdown(report.metrics)
        self.assertIn("Uniform 段落详情", markdown)
        self.assertIn("| 0.000 |", markdown)
        self.assertIn("第一章 绪论", markdown)

    def test_section_summary_table_rendered(self):
        report = analyze(self._sample_text(), language="zh")
        markdown = render_markdown(report.metrics)
        self.assertIn("| 章节 |", markdown)
        self.assertIn("MeanCV", markdown)


if __name__ == "__main__":
    unittest.main()
