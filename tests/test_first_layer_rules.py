# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE

import unittest

from scripts.detect_ai_patterns import AIPatternDetector
from scripts.multi_detector import RuleBasedDetector


class FirstLayerRuleDetectionTest(unittest.TestCase):
    def setUp(self):
        self.detector = AIPatternDetector()

    def issue_types(self, text):
        return {match.pattern_type for match in self.detector.detect_patterns(text)}

    def test_flags_chinese_english_and_number_spacing(self):
        matches = self.detector.detect_patterns("AI 论文在 2023 年提升了 20 %。")
        issue_types = {match.pattern_type for match in matches}
        suggestions = {match.suggestion for match in matches}

        self.assertIn("mixed_spacing", issue_types)
        self.assertIn("删除空格：AI论文", suggestions)
        self.assertIn("删除空格：2023年", suggestions)
        self.assertIn("删除空格：20%", suggestions)

    def test_flags_ascii_and_fullwidth_hyphen_chains(self):
        issue_types = self.issue_types("本文构建战略-组织-流程模型，并采用客户－渠道－服务路径。")

        self.assertIn("hyphen_chain", issue_types)

    def test_flags_english_double_quotes_in_chinese_context(self):
        issue_types = self.issue_types('访谈对象表示"流程需要调整"。')

        self.assertIn("english_double_quotes", issue_types)

    def test_multi_detector_uses_same_first_layer_rules(self):
        result = RuleBasedDetector().detect('访谈对象表示"流程需要调整"，并采用战略-组织-流程模型。')
        issue_types = {issue["type"] for issue in result.issues}

        self.assertIn("english_double_quotes", issue_types)
        self.assertIn("hyphen_chain", issue_types)


if __name__ == "__main__":
    unittest.main()
