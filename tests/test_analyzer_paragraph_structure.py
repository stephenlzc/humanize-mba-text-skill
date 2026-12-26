# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE

"""Unit tests for Dimension 8a — inter-paragraph structure uniformity analyzer."""

import unittest

from scripts.analyzers.paragraph_structure import analyze, ID


class ParagraphStructureAnalyzerTest(unittest.TestCase):
    def _identical_paragraphs(self, count=4):
        # All paragraphs share the same lead/tail + the same bucket pattern of
        # sentence lengths; therefore they should hit identical structure tuples.
        paragraph = (
            "通过调研发现，现状与预期存在差距。"
            "我们看到几方面问题：第一是数据来源；第二是流程；第三是配套机制。"
            "该结构需要进一步优化，方能落地。"
        )
        return [paragraph] * count

    def test_short_text_is_skipped(self):
        self.assertEqual(analyze("一两个段落没有分析意义。").issues, [])

    def test_four_consecutive_identical_paragraphs_trigger_medium(self):
        paragraphs = self._identical_paragraphs(count=4)
        # Pad each paragraph up to >=60 CJK chars so it qualifies.
        paragraphs = [p + "补充。" * 8 for p in paragraphs]
        text = "\n\n".join(paragraphs)
        report = analyze(text)
        self.assertTrue(report.issues, "should detect uniform structure runs")
        issues = report.issues
        self.assertTrue(all(i.analyzer_id == ID for i in issues))
        self.assertEqual(issues[0].severity, "medium")

    def test_six_consecutive_identical_paragraphs_promotes_to_high(self):
        paragraphs = self._identical_paragraphs(count=6)
        paragraphs = [p + "补充。" * 8 for p in paragraphs]
        text = "\n\n".join(paragraphs)
        report = analyze(text)
        self.assertEqual(report.issues[0].severity, "high")

    def test_high_variation_is_clean(self):
        paragraphs = [
            ("通过调研发现，现状与预期存在差距。" * 3 + "总结陈词。"),
            ("另一种角度切入，问题不同维度。" + "扩展。" * 30 + "小结。"),
            ("第三段又换风格，节奏明显。" + "略。" * 4 + "收束方式也不同。"),
        ]
        text = "\n\n".join(paragraphs)
        report = analyze(text)
        self.assertEqual(report.issues, [])


if __name__ == "__main__":
    unittest.main()
