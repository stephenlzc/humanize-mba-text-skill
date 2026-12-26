# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE

"""Pin the new ``ModifyEntry.before_after_example`` field.

The field is additive: it must always be present in the serialized form, and
must be either ``None`` or a ``{before, after}`` dict — never an empty dict,
string, or other type.
"""

from __future__ import annotations

import unittest

from scripts.analyzers._types import AnalyzerIssue
from scripts.analyzers.rewrite_planner import ModifyEntry, build_modify_plan


class ModifyEntryExampleFieldTest(unittest.TestCase):
    def test_to_dict_includes_example_field_default_none(self) -> None:
        entry = ModifyEntry(
            analyzer_id="x",
            severity="high",
            location="global",
            evidence="e",
            suggestion="s",
            rewrite_template="t",
            recommended_replacements=[],
            target_word_count_range=(1, 2),
        )
        data = entry.to_dict()
        self.assertIn("before_after_example", data)
        self.assertIsNone(data["before_after_example"])

    def test_modify_plan_carries_example_for_known_rule(self) -> None:
        # ``vague_attribution`` is a regex category with [[categories.examples]]
        # already populated in references/rules/categories/content.toml.
        plan = build_modify_plan(
            [
                AnalyzerIssue(
                    analyzer_id="vague_attribution",
                    severity="high",
                    confidence=0.9,
                    location="global",
                    evidence="有研究表明，企业文化对组织绩效具有重要影响",
                    suggestion="明确引用",
                )
            ]
        )
        self.assertEqual(len(plan), 1)
        data = plan[0].to_dict()
        self.assertIn("before_after_example", data)
        example = data["before_after_example"]
        self.assertIsInstance(example, dict)
        self.assertIn("before", example)
        self.assertIn("after", example)
        self.assertIn("研究表明", example["before"])

    def test_modify_plan_example_none_for_unknown_rule(self) -> None:
        # An analyzer id without a TOML category should still serialize; the
        # example simply defaults to None.
        plan = build_modify_plan(
            [
                AnalyzerIssue(
                    analyzer_id="unknown_does_not_exist",
                    severity="low",
                    confidence=0.5,
                    location="global",
                    evidence="e",
                    suggestion="s",
                )
            ]
        )
        self.assertEqual(len(plan), 1)
        data = plan[0].to_dict()
        self.assertIn("before_after_example", data)
        self.assertIsNone(data["before_after_example"])

    def test_target_word_count_range_still_a_list_of_two(self) -> None:
        # Backward-compat: tests/test_rewrite_planner.py pins this shape.
        entry = ModifyEntry(
            analyzer_id="x",
            severity="medium",
            location="global",
            evidence="e",
            suggestion="s",
            rewrite_template="t",
            recommended_replacements=[],
            target_word_count_range=(40, 120),
        )
        data = entry.to_dict()
        self.assertIsInstance(data["target_word_count_range"], list)
        self.assertEqual(len(data["target_word_count_range"]), 2)


if __name__ == "__main__":
    unittest.main()