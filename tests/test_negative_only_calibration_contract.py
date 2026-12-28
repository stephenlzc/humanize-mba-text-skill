# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE

"""Contract tests for v2.6 negative-only calibration (21/100/42 split)."""

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.detect_ai_patterns import (  # noqa: E402
    AI_SCORE_CALIBRATION_VERSION,
    AI_SCORE_HIGH_THRESHOLD,
    AI_SCORE_MEDIUM_THRESHOLD,
    ANALYZER_WEIGHT_OVERRIDES,
    AIPatternDetector,
)

V26 = json.loads((ROOT / "evals" / "human_corpus_calibration_v26.json").read_text(encoding="utf-8"))
SPLIT = json.loads((ROOT / "evals" / "human_corpus_split_v26.json").read_text(encoding="utf-8"))


class NegativeOnlyCalibrationContractTest(unittest.TestCase):
    def setUp(self):
        self.det = AIPatternDetector()
        self.rules = {c["id"]: c for c in self.det.rules["categories"]}

    def test_split_is_frozen_and_school_grouped(self):
        self.assertEqual(SPLIT["counts"]["reference"], 21)
        self.assertEqual(SPLIT["counts"]["tuning"], 100)
        self.assertEqual(SPLIT["counts"]["validation"], 42)
        self.assertEqual(len(SPLIT["reference"]["files"]), 21)
        self.assertEqual(len(SPLIT["tuning"]), 100)
        self.assertEqual(len(SPLIT["validation"]), 42)
        self.assertEqual(SPLIT["seed"], 20261228)
        tune_schools = {r["school"] for r in SPLIT["tuning"]}
        val_schools = {r["school"] for r in SPLIT["validation"]}
        self.assertFalse(tune_schools & val_schools)
        self.assertEqual(len(tune_schools), SPLIT["school_counts"]["tuning"])
        self.assertEqual(len(val_schools), SPLIT["school_counts"]["validation"])

    def test_calibration_meets_negative_target_on_locked_validation(self):
        self.assertEqual(V26["tool_version"], "2.6.0")
        self.assertEqual(V26["method"].split(";")[0], "negative-only weight calibration on 100 high-quality human MBA theses")
        self.assertEqual(AI_SCORE_CALIBRATION_VERSION, "2.6.0")
        self.assertEqual(V26["thresholds"]["high"], 25.0)
        self.assertEqual(V26["thresholds"]["medium"], 15.0)
        self.assertEqual(V26["thresholds"]["high"], AI_SCORE_HIGH_THRESHOLD)
        self.assertEqual(V26["thresholds"]["medium"], AI_SCORE_MEDIUM_THRESHOLD)
        self.assertFalse(V26["thresholds"]["changed_in_v26"])
        r = V26["results"]
        self.assertEqual(r["tuning"]["n"], 100)
        self.assertEqual(r["validation_locked"]["n"], 42)
        self.assertEqual(r["reference"]["n"], 21)
        for name in ("reference", "tuning", "validation_locked"):
            self.assertEqual(r[name]["true_negative_rate"], 1.0)
            self.assertGreaterEqual(r[name]["wilson_95ci"]["lower"], 0.80)
            self.assertTrue(all(s < AI_SCORE_HIGH_THRESHOLD for s in r[name]["scores"]))
            self.assertTrue(all(s < AI_SCORE_MEDIUM_THRESHOLD for s in r[name]["scores"]))
        self.assertAlmostEqual(r["validation_locked"]["wilson_95ci"]["lower"], 0.9162, places=4)
        self.assertEqual(r["validation_locked"]["true_negative_count"], 42)

    def test_weight_changes_are_applied_and_documented(self):
        expected = {
            "synonym_loop": 0.14,
            "empty_solution_verbs": 0.38,
            "fake_precision_decimal": 0.11,
            "unsupported_quantification": 0.45,
            "exaggerated_emphasis": 0.48,
            "uniform_sentence_rhythm": 0.39,
            "promotional_language": 0.42,
        }
        for pid, weight in expected.items():
            self.assertAlmostEqual(self.rules[pid]["weight"], weight, places=9)
            self.assertEqual(V26["weight_changes"][pid]["new_weight"], weight)
            self.assertLess(weight, V26["weight_changes"][pid]["old_weight"])
        self.assertEqual(ANALYZER_WEIGHT_OVERRIDES["uniform_sentence_length"], 0.4)
        self.assertEqual(V26["weight_changes"]["uniform_sentence_length"]["new_weight"], 0.4)
        # unchanged high-signal rule
        self.assertEqual(self.rules["ai_buzzwords"]["weight"], 1.0)

    def test_v26_reduces_human_false_positive_headroom(self):
        r = V26["results"]
        for name in ("reference", "tuning", "validation_locked"):
            self.assertLess(r[name]["score_stats"]["mean"], r[name]["baseline_v25_stats"]["mean"])
            self.assertLess(r[name]["score_stats"]["max"], r[name]["baseline_v25_stats"]["max"])
        # Tuning-set max was 20.8 under v2.5; v2.6 leaves substantial headroom.
        self.assertLess(r["tuning"]["score_stats"]["max"], 10.0)
        self.assertEqual(r["tuning"]["below_medium_count"], 100)
        self.assertEqual(r["validation_locked"]["below_medium_count"], 42)

    def test_tuning_rule_audit_and_synthetic_stress(self):
        audit = V26["tuning_rule_audit"]
        self.assertTrue(audit)
        self.assertEqual(audit[0]["pattern_type"], "empty_solution_verbs")
        total_share = sum(x["score_share"] for x in audit)
        self.assertAlmostEqual(total_share, 1.0, places=2)
        stress = V26["synthetic_stress_check"]
        self.assertTrue(stress["all_templates_ge_high"])
        self.assertTrue(all(s >= AI_SCORE_HIGH_THRESHOLD for s in stress["template_samples"]))
        self.assertTrue(all(s < AI_SCORE_HIGH_THRESHOLD for s in stress["natural_samples"]))
        self.assertEqual(stress["natural_max"], max(stress["natural_samples"]))
        self.assertLess(stress["natural_mean"], AI_SCORE_MEDIUM_THRESHOLD)
        self.assertTrue(any("not real positives" in s.lower() or "not real-world" in s.lower() for s in V26["limitations"]))

    def test_runtime_report_carries_calibration_version(self):
        rep = self.det.generate_report("本段用于检查校准版本。")
        self.assertEqual(rep["summary"]["calibration_version"], "2.6.0")
        self.assertIn("v2.6", rep["summary"]["score_note"])


if __name__ == "__main__":
    unittest.main()
