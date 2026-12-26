import unittest

from scripts.feedback_generator import FeedbackGenerator


class FeedbackRuleSourceTest(unittest.TestCase):
    def test_feedback_generator_knows_shared_toml_rule_types(self):
        generator = FeedbackGenerator()

        for issue_type in ("mixed_spacing", "hyphen_chain", "english_double_quotes"):
            with self.subTest(issue_type=issue_type):
                self.assertIn(issue_type, generator.modification_rules)
                rule = generator.modification_rules[issue_type]
                self.assertTrue(rule.description)
                self.assertTrue(rule.pattern)


if __name__ == "__main__":
    unittest.main()
