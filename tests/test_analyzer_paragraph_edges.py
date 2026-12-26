# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE

"""Unit tests for Dimension 10 — paragraph-edge template repetition analyzer."""

import unittest

from scripts.analyzers.paragraph_edges import analyze, ID


class ParagraphEdgesAnalyzerTest(unittest.TestCase):
    def _paragraphs(self, *first_sentences_with_trails):
        # Build paragraphs where each starts with the given 6-char prefix and ends with a fixed suffix.
        paragraphs = []
        for prefix, _ in first_sentences_with_trails:
            body = "中段内容填充用以撑起段落长度。" * 3
            paragraphs.append(f"{prefix}，{body}。这一段最后一句用于收束。")
        return paragraphs

    def test_short_text_is_skipped(self):
        self.assertEqual(analyze("几句话而已，不构成段落分析样本。").issues, [])

    def test_three_consecutive_same_leading(self):
        prefix = "通过上述分析"
        paragraphs = self._paragraphs(*[(prefix, None)] * 4)
        text = "\n\n".join(paragraphs)
        report = analyze(text)
        lead_issues = [i for i in report.issues if "段首" in i.evidence]
        self.assertTrue(lead_issues, "should detect 3+ consecutive identical leads")
        self.assertEqual(lead_issues[0].severity, "medium")
        self.assertEqual(lead_issues[0].analyzer_id, ID)

    def test_five_consecutive_same_leading_promotes_to_high(self):
        prefix = "综上所述"
        paragraphs = self._paragraphs(*[(prefix, None)] * 5)
        text = "\n\n".join(paragraphs)
        report = analyze(text)
        lead_issues = [i for i in report.issues if "段首" in i.evidence]
        self.assertTrue(lead_issues)
        self.assertEqual(lead_issues[0].severity, "high")

    def test_two_consecutive_is_not_flagged(self):
        prefix = "由此可见"
        paragraphs = self._paragraphs(*[(prefix, None)] * 2)
        text = "\n\n".join(paragraphs)
        report = analyze(text)
        self.assertEqual([i for i in report.issues if "段首" in i.evidence], [])


if __name__ == "__main__":
    unittest.main()
