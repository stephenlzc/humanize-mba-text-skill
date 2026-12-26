# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE

import tempfile
import textwrap
import unittest
from pathlib import Path

from scripts.detect_ai_patterns import AIPatternDetector


class DetectRuleSourceTest(unittest.TestCase):
    def test_ai_pattern_detector_can_load_patterns_from_external_toml(self):
        with tempfile.TemporaryDirectory() as tmp:
            rules = Path(tmp) / "rules.toml"
            rules.write_text(
                textwrap.dedent(
                    r'''
                    version = "test"

                    [user_constraints]
                    avoid_overly_mechanical_rewriting = true

                    [[categories]]
                    id = "custom_external_rule"
                    name = "外部规则"
                    severity = "medium"
                    weight = 0.9
                    description = "测试外部规则加载"
                    rewrite_mode = "manual"
                    signals = ["外部规则词"]
                    regex_patterns = ["外部规则词"]
                    rewrite_principles = ["使用外部规则建议"]
                    '''
                ).strip()
                + "\n",
                encoding="utf-8",
            )

            detector = AIPatternDetector(rule_path=rules)
            matches = detector.detect_patterns("这里包含外部规则词，但不应自带匹配赋能。")

        self.assertEqual({match.pattern_type for match in matches}, {"custom_external_rule"})
        self.assertEqual(matches[0].pattern_name, "外部规则")
        self.assertEqual(matches[0].suggestion, "使用外部规则建议")


if __name__ == "__main__":
    unittest.main()
