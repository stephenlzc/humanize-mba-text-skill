# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE

import unittest

from scripts.rule_loader import load_rules


class RuleDepthTest(unittest.TestCase):
    def test_rule_file_has_rich_ai_feature_taxonomy(self):
        categories = load_rules()["categories"]

        self.assertGreaterEqual(len(categories), 60)

    def test_every_category_has_examples_and_false_positive_notes(self):
        categories = load_rules()["categories"]
        missing_examples = [c["id"] for c in categories if not c.get("examples")]
        weak_false_positive_notes = [
            c["id"] for c in categories if len(c.get("false_positive_notes", [])) < 2
        ]

        self.assertEqual(missing_examples, [])
        self.assertEqual(weak_false_positive_notes, [])


if __name__ == "__main__":
    unittest.main()
