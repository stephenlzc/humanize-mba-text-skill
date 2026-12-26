# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE

"""Verify the four target categories carry `phrase_replacements` in TOML.

The dict supplies `phrase_replacements` for high-impact rewrite rules whose
replacement is enumerable as a phrase swap. Categories without this field can
still be detected and rewritten via the directional `_SKELETONS` templates in
`scripts/analyzers/rewrite_planner.py`; this test only pins the four that
explicitly carry phrase-level swaps.
"""

from __future__ import annotations

import unittest

from scripts.rule_loader import load_rules


EXPECTED_IDS = {
    "ai_buzzwords",
    "empty_solution_verbs",
    "vague_attribution",
    "unsupported_quantification",
}


class PhraseReplacementsSchemaTest(unittest.TestCase):
    def test_required_categories_carry_phrase_replacements(self) -> None:
        rules = load_rules()
        by_id = {category["id"]: category for category in rules.get("categories", [])}
        for category_id in EXPECTED_IDS:
            self.assertIn(category_id, by_id, f"{category_id} not present in TOML")
            category = by_id[category_id]
            self.assertIn(
                "phrase_replacements",
                category,
                f"{category_id} missing phrase_replacements field",
            )
            entries = category["phrase_replacements"]
            self.assertIsInstance(entries, list)
            self.assertGreater(len(entries), 0, f"{category_id} has empty phrase_replacements")

    def test_phrase_replacements_format(self) -> None:
        rules = load_rules()
        for category in rules.get("categories", []):
            for entry in category.get("phrase_replacements", []):
                self.assertIsInstance(entry, str)
                self.assertIn(
                    "→",
                    entry,
                    f"malformed phrase_replacement in {category.get('id')!r}: {entry!r}",
                )


if __name__ == "__main__":
    unittest.main()