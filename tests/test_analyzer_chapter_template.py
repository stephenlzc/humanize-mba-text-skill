# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE

"""Unit tests for Dimension 8b — chapter-template uniformity analyzer."""

import unittest

from scripts.analyzers.chapter_template import analyze, ID


def _make_chapter_body(intro, sentence_count, with_lookout=False):
    sentences = []
    for i in range(sentence_count):
        sentences.append(f"这是第{i+1}句正文内容，撑起段落长度，使本段接近真实写作长度。")
    if with_lookout:
        sentences.append("本章的对策与展望如下。")
        sentences.append("首先关注短期目标，其次关注长期机制配合运行，避免落地形式化。")
    body = "".join(sentences)
    # Title on its own line so split_chapters can detect the marker.
    return f"{intro}\n{body}"


class ChapterTemplateAnalyzerTest(unittest.TestCase):
    def test_short_text_is_skipped(self):
        self.assertEqual(analyze("内容不够长，根本成不了一章。").issues, [])

    def test_three_consecutive_similar_chapters_trigger_medium(self):
        intro = "本章介绍研究背景与意义"
        # Each chapter: title-line + body of 4 paragraphs (3 sentences each).
        chapter_blocks = []
        for n in range(3):
            paras = "\n\n".join(
                "".join(f"这是第{i}句正文，撑起段落长度。".split("，")[0] + "，撑起段落长度，使本段接近真实写作长度。" for i in range(3))
                for _ in range(2)
            )
            chapter_blocks.append(f"第{['一','二','三'][n]}章 {intro}\n{paras}\n\n本章的对策与展望如下。")
        text = "\n\n".join(chapter_blocks)
        report = analyze(text)
        self.assertTrue(report.issues, f"expected issues, got {report.issues}")
        self.assertEqual(report.issues[0].analyzer_id, ID)
        self.assertEqual(report.issues[0].severity, "medium")

    def test_five_consecutive_similar_chapters_promote_to_high(self):
        intro = "本章回顾相关理论"
        chapter_blocks = []
        for n in range(5):
            paras = "\n\n".join(
                "这是支撑本段长度的句子。" * 6 for _ in range(2)
            )
            chapter_blocks.append(f"第{['一','二','三','四','五'][n]}章 {intro}\n{paras}\n\n本章的对策与展望如下。")
        text = "\n\n".join(chapter_blocks)
        report = analyze(text)
        self.assertTrue(report.issues)
        self.assertEqual(report.issues[0].severity, "high")

    def test_varied_chapters_are_clean(self):
        intros = [
            "本章介绍研究背景与意义",
            "本章将说明研究方法",
            "本章进行实证分析",
            "本章给出对策与建议",
        ]
        chapter_blocks = []
        for n, intro in enumerate(intros):
            paras_count = [2, 4, 8, 3][n]
            paras = "\n\n".join("这是支撑本段长度的句子。" * 6 for _ in range(paras_count))
            tail = "\n\n本章的小结和展望段落。" if n % 2 else ""
            chapter_blocks.append(f"第{['一','二','三','四'][n]}章 {intro}\n{paras}{tail}")
        text = "\n\n".join(chapter_blocks)
        report = analyze(text)
        self.assertEqual(report.issues, [])


if __name__ == "__main__":
    unittest.main()
