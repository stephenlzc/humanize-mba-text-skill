# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE

import unittest
from pathlib import Path

from scripts.rule_loader import load_rule_index, load_rules, iter_regex_categories


class ProgressiveRuleLoadingTest(unittest.TestCase):
    def test_default_manifest_is_lightweight_and_points_to_split_directory(self):
        manifest = Path("references/chinese-paper-humanization-rules.toml")
        text = manifest.read_text(encoding="utf-8")

        self.assertLess(len(text.splitlines()), 80)
        self.assertIn("[split_rules]", text)
        self.assertIn('directory = "rules"', text)

    def test_index_loads_without_loading_categories(self):
        index = load_rule_index()

        self.assertIn("rule_files", index)
        self.assertGreaterEqual(len(index["rule_files"]), 5)
        self.assertNotIn("categories", index)

    def test_can_load_only_one_rule_group(self):
        formatting = load_rules(include_groups=["formatting"])
        all_rules = load_rules()

        formatting_ids = {category["id"] for category in formatting["categories"]}
        all_ids = {category["id"] for category in all_rules["categories"]}

        self.assertIn("mixed_spacing", formatting_ids)
        self.assertIn("english_double_quotes", formatting_ids)
        self.assertNotIn("ai_buzzwords", formatting_ids)
        self.assertLess(len(formatting_ids), len(all_ids))

    def test_iter_regex_categories_can_load_selected_ids(self):
        selected = list(iter_regex_categories(include_category_ids=["ai_buzzwords"]))

        self.assertEqual([category["id"] for category in selected], ["ai_buzzwords"])
        self.assertTrue(selected[0]["regex_patterns"])


if __name__ == "__main__":
    unittest.main()
