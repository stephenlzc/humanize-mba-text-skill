# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE

"""Unit tests for Dimension 6 — sentence-length uniformity analyzer."""

import unittest

from scripts.analyzers.sentence_length import analyze, ID, CV_HARD, CV_SOFT


class SentenceLengthAnalyzerTest(unittest.TestCase):
    def _uniform_paragraphs(self, count, sentence_count=5, sentence_chars=15):
        # All sentences exactly the same length → CV=0.
        sentences = ["测" * sentence_chars for _ in range(sentence_count)]
        paragraph = "。".join(sentences) + "。"
        return [paragraph] * count

    def test_short_text_is_skipped(self):
        report = analyze("很短")
        self.assertEqual(report.issues, [])
        self.assertEqual(report.metrics.get("sentence_cv"), 0.0)

    def test_uniform_corpora_triggers_high_severity(self):
        paragraphs = self._uniform_paragraphs(count=5, sentence_count=4, sentence_chars=12)
        text = "\n\n".join(paragraphs)
        report = analyze(text)
        self.assertTrue(report.issues, "expected issues for uniform sentence length")
        issue = report.issues[0]
        self.assertEqual(issue.analyzer_id, ID)
        self.assertEqual(issue.severity, "high")
        self.assertLess(report.metrics["sentence_cv"], CV_HARD)

    def test_human_like_variance_produces_no_issue(self):
        sentences = [
            "一句三四个字。",
            "另一句偏长写得更有节奏感。",
            "短。",
            "比较长的句子，目的是让节奏变化更自然一些。",
        ]
        paragraph = "".join(sentences)
        text = "\n\n".join([paragraph] * 5)
        report = analyze(text)
        self.assertEqual(report.issues, [])

    def test_paragraphs_below_minimum_lengths_are_filtered(self):
        # Paragraphs < 30 CJK chars must be filtered — remaining corpus < 3 paragraphs.
        text = "\n\n".join(["很短的一段。"] * 10)
        report = analyze(text)
        self.assertEqual(report.issues, [])

    def test_metrics_include_paragraph_cv_aggregates(self):
        paragraphs = self._uniform_paragraphs(count=4, sentence_count=4, sentence_chars=12)
        text = "\n\n".join(paragraphs)
        report = analyze(text)
        self.assertIn("paragraph_cv_mean", report.metrics)
        self.assertIn("paragraph_cv_median", report.metrics)
        self.assertIn("paragraph_cv_min", report.metrics)
        self.assertIn("paragraph_cv_max", report.metrics)
        self.assertEqual(report.metrics["n_paragraphs_analyzed"], 4)
        self.assertEqual(report.metrics["uniform_paragraph_count"], 4)
        self.assertEqual(report.metrics["uniform_paragraph_ratio"], 1.0)

    def test_metrics_include_cv_distribution_and_histogram(self):
        paragraphs = self._uniform_paragraphs(count=5, sentence_count=4, sentence_chars=20)
        text = "\n\n".join(paragraphs)
        report = analyze(text)
        self.assertIn("cv_distribution", report.metrics)
        self.assertIn("sentence_length_histogram", report.metrics)
        self.assertIn("sections", report.metrics)
        self.assertIn("uniform_paragraphs", report.metrics)

    def test_individual_uniform_paragraphs_appear_as_issues(self):
        paragraphs = self._uniform_paragraphs(count=4, sentence_count=4, sentence_chars=12)
        text = "\n\n".join(paragraphs)
        report = analyze(text)
        individual_issues = [i for i in report.issues if i.location.startswith("paragraph:")]
        self.assertTrue(individual_issues, "expected per-paragraph issues")
        for issue in individual_issues:
            self.assertEqual(issue.analyzer_id, ID)
            self.assertIn("CV=", issue.evidence)

    def test_low_uniform_ratio_does_not_over_trigger(self):
        # Three uniform paragraphs mixed with many varied ones → ratio below 35%.
        uniform = self._uniform_paragraphs(count=3, sentence_count=4, sentence_chars=20)
        varied = [
            "短句。" + "这是一个明显更长的句子用来拉散长度分布。" * 4 + "结束。",
            "第一句相对长一些用来铺垫整体论述。" + "短。" + "中等长度的句子放在中间。" + "很长很长很长很长很长很长很长。",
            "长句子在这里起到重要作用支撑论点。" + "短。" + "中等的句子。" + "超长超长超长超长超长超长超长超长。",
            "这是一个比较长的句子用于开头。" + "短句。" + "中等长度句子。" + "结尾用一个更长的句子来收尾。",
        ]
        text = "\n\n".join(uniform + varied + varied + varied)
        report = analyze(text)
        ratio = report.metrics.get("uniform_paragraph_ratio", 1.0)
        self.assertLess(ratio, 0.35, "test setup should yield ratio below 35%")
        high_issues = [i for i in report.issues if i.severity == "high"]
        self.assertFalse(
            any("uniform 段落占比过高" in i.evidence for i in high_issues),
            "should not flag ratio as high when below 35%",
        )


class SentenceLengthEnglishTest(unittest.TestCase):
    def _uniform_en_paragraphs(self, count, sentence_count=5, words_per_sentence=8):
        sentence = " ".join(["Word"] * words_per_sentence)
        paragraph = ". ".join([sentence] * sentence_count) + "."
        return [paragraph] * count

    def test_english_uniform_text_triggers_issue(self):
        paragraphs = self._uniform_en_paragraphs(count=5, sentence_count=5, words_per_sentence=10)
        text = "\n\n".join(paragraphs)
        report = analyze(text, language="en")
        self.assertTrue(report.issues, "expected issues for uniform English sentences")
        self.assertEqual(report.metrics.get("length_unit"), "词")
        self.assertEqual(report.metrics.get("n_paragraphs_analyzed"), 5)

    def test_english_varied_text_produces_no_issue(self):
        paragraphs = [
            "Short. This is a moderately long sentence with several words. Tiny.",
            "One longer sentence here for rhythm. Brief. Another medium sentence.",
            "A sentence. A much longer sentence with more content and detail. End.",
            "Briefly. A comprehensive sentence that contains a lot of information. Done.",
            "First. Then a longer explanation with multiple words follows here. Stop.",
        ]
        text = "\n\n".join(paragraphs)
        report = analyze(text, language="en")
        # High-severity issues should not appear; low ratio issues are acceptable.
        high_issues = [i for i in report.issues if i.severity == "high"]
        self.assertFalse(high_issues)

    def test_english_histogram_uses_word_buckets(self):
        paragraphs = self._uniform_en_paragraphs(count=5, sentence_count=5, words_per_sentence=12)
        text = "\n\n".join(paragraphs)
        report = analyze(text, language="en")
        histogram = report.metrics.get("sentence_length_histogram", {})
        self.assertIn("10-15", histogram)


if __name__ == "__main__":
    unittest.main()
