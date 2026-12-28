#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE

"""v2.6 negative-only calibration: 21 reference / 100 tuning / 42 locked validation.

This script does not use real positive (AI-written) examples.  It quantifies how
the calibrated weights behave on human-written MBA theses, reports the rule-level
false-positive audit on the tuning split, and evaluates the locked validation
split once.  Synthetic template/natural samples from ``evals/cases.json`` are
reported only as a sensitivity stress check, never as real-world positives.

Run (requires the local gitignored corpus):
    python3 evals/negative_only_calibration.py
Outputs:
    evals/human_corpus_calibration_v26.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import statistics as st
import sys
from collections import defaultdict
from typing import Any, Dict, List

_ROOT = Path(__file__).resolve().parents[1]
_EVALS = Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
if str(_EVALS) not in sys.path:
    sys.path.insert(0, str(_EVALS))

from scripts.detect_ai_patterns import (  # noqa: E402
    AI_SCORE_CALIBRATION_VERSION,
    AI_SCORE_HIGH_THRESHOLD,
    AI_SCORE_MEDIUM_THRESHOLD,
    ANALYZER_WEIGHT_OVERRIDES,
    AIPatternDetector,
    _SEVERITY_WEIGHT,
)
from human_corpus_calibration import (  # noqa: E402
    clean_thesis_text,
    wilson_interval,
)

PROJECT_ROOT = _ROOT
CORPUS_DIR = PROJECT_ROOT / "human-writing-paper"
SPLIT_PATH = PROJECT_ROOT / "evals" / "human_corpus_split_v26.json"
OUT_PATH = PROJECT_ROOT / "evals" / "human_corpus_calibration_v26.json"
CASES_PATH = PROJECT_ROOT / "evals" / "cases.json"

# v2.5 -> v2.6 effective weight changes (audit trail; runtime values are read from
# the TOML files / ANALYZER_WEIGHT_OVERRIDES and checked below).
WEIGHT_CHANGES = {
    "synonym_loop": {"old_weight": 0.55, "new_weight": 0.14, "kind": "regex"},
    "empty_solution_verbs": {"old_weight": 0.75, "new_weight": 0.38, "kind": "regex"},
    "fake_precision_decimal": {"old_weight": 0.55, "new_weight": 0.11, "kind": "regex"},
    "unsupported_quantification": {"old_weight": 0.90, "new_weight": 0.45, "kind": "regex"},
    "exaggerated_emphasis": {"old_weight": 0.80, "new_weight": 0.48, "kind": "regex"},
    "uniform_sentence_rhythm": {"old_weight": 0.55, "new_weight": 0.39, "kind": "regex"},
    "promotional_language": {"old_weight": 0.60, "new_weight": 0.42, "kind": "regex"},
    "uniform_sentence_length": {"old_weight": 1.00, "new_weight": 0.40, "kind": "analyzer"},
}


def _score_stats(values: List[float]) -> Dict[str, Any]:
    if not values:
        return {"n": 0}
    v = sorted(values)
    return {
        "n": len(v),
        "min": round(v[0], 2),
        "max": round(v[-1], 2),
        "mean": round(st.mean(v), 2),
        "median": round(st.median(v), 2),
        "sd": round(st.stdev(v), 2) if len(v) > 1 else 0.0,
        "p95": round(v[min(len(v) - 1, int(0.95 * (len(v) - 1)))], 2),
    }


def _score_for_report(report: Dict[str, Any], text_len: int, *, reverse_calibration: bool = False) -> float:
    """Recompute the expression score from matches (or reverse v2.6 weights)."""
    if text_len <= 0:
        return 0.0
    total = 0.0
    for m in report["matches"]:
        if m["pattern_type"] not in report["_expression_ids"]:
            continue
        w = float(m.get("weight", 0.5))
        if reverse_calibration and m["pattern_type"] in WEIGHT_CHANGES:
            ch = WEIGHT_CHANGES[m["pattern_type"]]
            w = w * (float(ch["old_weight"]) / float(ch["new_weight"]))
        total += _SEVERITY_WEIGHT.get(m["severity"], 1) * max(0.0, w)
    return round(min(100.0, total / (text_len / 100.0) * 10.0), 1)


def _report_for_text(detector: AIPatternDetector, raw: str) -> Dict[str, Any]:
    body, _, _ = clean_thesis_text(raw)
    report = detector.generate_report(body)
    report["_expression_ids"] = {m["pattern_type"] for m in report["matches"] if m["pattern_type"] not in detector.formatting_ids}
    return {"text_len": len(body), "report": report}


def _assert_weights(detector: AIPatternDetector) -> None:
    rules = {c["id"]: c for c in detector.rules["categories"]}
    for pid, ch in WEIGHT_CHANGES.items():
        actual = float(rules[pid]["weight"]) if ch["kind"] == "regex" else float(ANALYZER_WEIGHT_OVERRIDES.get(pid, 1.0))
        if abs(actual - float(ch["new_weight"])) > 1e-9:
            raise SystemExit(f"weight mismatch for {pid}: runtime {actual}, expected {ch['new_weight']}")


def _load_cases() -> Dict[str, Any]:
    return json.loads(CASES_PATH.read_text(encoding="utf-8"))


def _corpus_text_path(rec: Dict[str, Any], split_name: str) -> Path:
    if split_name == "reference":
        return CORPUS_DIR / ".extracted" / (Path(rec["file"]).stem + ".txt")
    return CORPUS_DIR / "pre2019" / ".extracted" / (Path(rec["file"]).stem + ".txt")


def build_calibration() -> Dict[str, Any]:
    split = json.loads(SPLIT_PATH.read_text(encoding="utf-8"))
    counts = split["counts"]
    if (counts["reference"], counts["tuning"], counts["validation"]) != (21, 100, 42):
        raise SystemExit(f"unexpected split counts: {counts}")
    # Ensure tuning/validation are disjoint at school level.
    t_schools = {r["school"] for r in split["tuning"]}
    v_schools = {r["school"] for r in split["validation"]}
    if t_schools & v_schools:
        raise SystemExit("tuning/validation share schools; split is not group-clean")

    det = AIPatternDetector()
    _assert_weights(det)

    # Reference / tuning / validation (pre2019 validation items have full metadata;
    # reference set stores only file names from the v2.5 corpus calibration artifact).
    artifacts: Dict[str, List[Dict[str, Any]]] = {}
    for part in ("reference", "tuning", "validation"):
        vals = []
        items = split[part] if part != "reference" else [{"file": f} for f in split["reference"]["files"]]
        for rec in items:
            path = _corpus_text_path(rec, part)
            if not path.exists():
                raise FileNotFoundError(f"missing local text: {path}")
            raw = path.read_text(encoding="utf-8", errors="replace")
            item = _report_for_text(det, raw)
            item["file"] = rec["file"]
            item["school"] = rec.get("school") or "(original reference corpus)"
            vals.append(item)
        artifacts[part] = vals

    def summarize(part: str) -> Dict[str, Any]:
        vals = artifacts[part]
        scores = [v["report"]["summary"]["ai_score"] for v in vals]
        baseline = [_score_for_report(v["report"], v["text_len"], reverse_calibration=True) for v in vals]
        tn = sum(s < AI_SCORE_HIGH_THRESHOLD for s in scores)
        return {
            "n": len(vals),
            "scores": scores,
            "score_stats": _score_stats(scores),
            "baseline_v25_scores": baseline,
            "baseline_v25_stats": _score_stats(baseline),
            "true_negative_count": tn,
            "true_negative_rate": round(tn / len(vals), 4) if vals else 0.0,
            "wilson_95ci": wilson_interval(tn, len(vals)),
            "below_medium_count": sum(s < AI_SCORE_MEDIUM_THRESHOLD for s in scores),
        }

    out: Dict[str, Any] = {
        "schema_version": "1.0",
        "tool_version": AI_SCORE_CALIBRATION_VERSION,
        "detector_schema_version": "2.2",
        "method": (
            "negative-only weight calibration on 100 high-quality human MBA theses; "
            "21 original reference theses are reported separately; 42 school-grouped "
            "held-out theses are evaluated once and never used to tune weights or thresholds. "
            "Synthetic cases.json samples are a sensitivity stress check only, not real positives."
        ),
        "split": {
            "seed": split["seed"],
            "counts": counts,
            "school_counts": {
                "reference": "see original calibration corpus",
                "tuning": len(t_schools),
                "validation": len(v_schools),
            },
            "tuning_validation_school_disjoint": True,
            "source": "evals/human_corpus_split_v26.json",
        },
        "thresholds": {
            "high": AI_SCORE_HIGH_THRESHOLD,
            "medium": AI_SCORE_MEDIUM_THRESHOLD,
            "changed_in_v26": False,
        },
        "weight_changes": WEIGHT_CHANGES,
        "results": {
            "reference": summarize("reference"),
            "tuning": summarize("tuning"),
            "validation_locked": summarize("validation"),
        },
        "synthetic_stress_check": {},
        "limitations": [
            "No real positive (AI-generated) labels are used; therefore this is false-positive/headroom calibration, not a supervised AI detector training run.",
            "The 42-paper validation set is the only held-out negative estimate; it is not used to tune weights or thresholds.",
            "All new negative papers are 2018 MBA/EMBA theses; cross-year and cross-discipline generalization is not established.",
            "Synthetic cases.json template/natural samples are hand-built stress checks, not real-world positive/negative prevalence estimates.",
            "Wilson intervals treat theses as independent; school-level clustering may make the true uncertainty slightly wider.",
        ],
    }

    # Rule-level audit on the tuning split, using the *current* calibrated weights.
    rule_stats = defaultdict(lambda: {"hits": 0, "docs": set(), "weighted": 0.0, "score_contrib": 0.0})
    for v in artifacts["tuning"]:
        rep = v["report"]
        L = max(v["text_len"], 1)
        for m in rep["matches"]:
            if m["pattern_type"] in det.formatting_ids:
                continue
            pid = m["pattern_type"]
            w = float(m.get("weight", 0.5))
            wt = _SEVERITY_WEIGHT.get(m["severity"], 1) * max(0.0, w)
            a = rule_stats[pid]
            a["hits"] += 1
            a["docs"].add(v["file"])
            a["weighted"] += wt
            a["score_contrib"] += wt / (L / 100.0) * 10.0
    total_contrib = sum(a["score_contrib"] for a in rule_stats.values()) or 1.0
    out["tuning_rule_audit"] = sorted(
        [
            {
                "pattern_type": pid,
                "hits": a["hits"],
                "documents_hit": len(a["docs"]),
                "document_prevalence": round(len(a["docs"]) / len(artifacts["tuning"]), 3),
                "score_contribution": round(a["score_contrib"], 2),
                "score_share": round(a["score_contrib"] / total_contrib, 4),
                "weighted_hits": round(a["weighted"], 2),
            }
            for pid, a in rule_stats.items()
        ],
        key=lambda x: -x["score_contribution"],
    )

    # Public synthetic stress check (guards that calibration did not collapse sensitivity).
    cases = _load_cases()
    stress = {}
    for key in ("natural_samples", "template_samples"):
        vals = []
        for text in cases.get(key, []):
            rep = det.generate_report(text)
            vals.append(rep["summary"]["ai_score"])
        stress[key] = vals
    stress["template_min"] = min(stress["template_samples"]) if stress["template_samples"] else None
    stress["natural_max"] = max(stress["natural_samples"]) if stress["natural_samples"] else None
    stress["all_templates_ge_high"] = all(s >= AI_SCORE_HIGH_THRESHOLD for s in stress["template_samples"])
    stress["natural_mean"] = round(st.mean(stress["natural_samples"]), 2) if stress["natural_samples"] else 0.0
    out["synthetic_stress_check"] = stress
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Run v2.6 negative-only calibration")
    parser.add_argument("--json-out", default=str(OUT_PATH))
    args = parser.parse_args(argv)
    try:
        result = build_calibration()
    except FileNotFoundError as e:
        print(f"错误: {e}", file=sys.stderr)
        return 2
    out = Path(args.json_out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    r = result["results"]
    print("v2.6 negative-only calibration")
    for name in ("reference", "tuning", "validation_locked"):
        s = r[name]
        print(
            f"  {name:16s} n={s['n']:3d} mean={s['score_stats']['mean']:5.2f} "
            f"max={s['score_stats']['max']:5.2f} TNR={s['true_negative_count']}/{s['n']} "
            f"Wilson95={s['wilson_95ci']['lower_pct']:.2f}–{s['wilson_95ci']['upper_pct']:.2f}%"
        )
    print(f"  synthetic templates: {result['synthetic_stress_check']['template_samples']}")
    print(f"  synthetic natural:   {result['synthetic_stress_check']['natural_samples']}")
    print(f"JSON saved: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
