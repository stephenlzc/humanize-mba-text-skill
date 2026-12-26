# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE

import unittest

from scripts.rule_loader import load_rules


class RuleLoaderTest(unittest.TestCase):
    def test_loads_first_layer_rules_from_default_document(self):
        rules = load_rules()

        self.assertTrue(rules["user_constraints"]["avoid_overly_mechanical_rewriting"])

        categories = {category["id"]: category for category in rules["categories"]}
        for category_id in ("mixed_spacing", "hyphen_chain", "english_double_quotes"):
            self.assertIn(category_id, categories)
            self.assertTrue(categories[category_id]["signals"])
            self.assertTrue(categories[category_id]["rewrite_principles"])


if __name__ == "__main__":
    unittest.main()
