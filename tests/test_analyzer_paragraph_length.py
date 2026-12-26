# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE

"""Unit tests for Dimension 9 — paragraph-length uniformity analyzer."""

import unittest

from scripts.analyzers.paragraph_length import analyze, ID


class ParagraphLengthAnalyzerTest(unittest.TestCase):
    def test_short_text_is_skipped(self):
        self.assertEqual(analyze("三两句话，不够分析。").issues, [])

    def test_uniform_paragraphs_trigger_high_severity(self):
        paragraph = "这是一段正文，故意把字数控制在差不多的范围内以便测试。" * 4  # ~40 chars
        text = "\n\n".join([paragraph] * 6)
        report = analyze(text)
        self.assertTrue(report.issues, "uniform paragraphs should trigger high severity")
        self.assertEqual(report.issues[0].severity, "high")
        self.assertEqual(report.issues[0].analyzer_id, ID)

    def test_high_variation_is_clean(self):
        short = "短段。短段。"
        long_ = "长长长长长长长长长" * 8 + "，使得段落长度差异明显。" * 5
        paragraphs = [short, long_, short, long_, short, long_]
        text = "\n\n".join(p * 4 for p in paragraphs)
        report = analyze(text)
        self.assertEqual(report.issues, [])

    def test_too_few_paragraphs_is_clean(self):
        # MIN_PARAGRAPHS = 5; 4 paragraphs should be insufficient.
        paragraph = "测" * 50
        text = "\n\n".join([paragraph] * 4)
        report = analyze(text)
        self.assertEqual(report.issues, [])


if __name__ == "__main__":
    unittest.main()
