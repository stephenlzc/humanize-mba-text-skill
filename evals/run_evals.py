#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE

"""公开评测门禁（Evaluation Gate）：不误伤、分离度与事实保真回归测试。

目标：
1. 不误伤自然写作：写得具体、有节奏、有数据出处的真人风格 MBA 段落不应被高分误判。
2. 模板腔可区分：明显 AI 套话模板的规则密度均值应显著高于自然写作均值。
3. 事实保真回归：忠实改写 100% 通过 fact_guard，数字篡改或否定反转 100% 被拦截。
4. 安全自动修复无副作用：对自然段跑 --apply 白名单格式清理，不改动任何字词锚点。

运行：
    python3 evals/run_evals.py [--json evals_result.json]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.detect_ai_patterns import (  # noqa: E402
    AI_SCORE_HIGH_THRESHOLD,
    AI_SCORE_MEDIUM_THRESHOLD,
    AIPatternDetector,
)
from scripts.fact_guard import compare_anchors  # noqa: E402
from scripts.feedback_generator import FeedbackGenerator  # noqa: E402


# 与 v2.5 人类语料校准后的 ai_score 阈值一致：
# - 自然段单段不得进入 high（ai_score >= 25）；实测最高 22.1，落在 medium 带
# - 自然段均值必须低于 medium 阈值（15）；实测均值 ~5.0
# - 模板段单段必须 >= high 阈值（25）；实测最低 26.7
# - 模板均值与自然均值分离度 >= 30
MAX_NATURAL_SAMPLE_SCORE = AI_SCORE_HIGH_THRESHOLD
MAX_NATURAL_MEAN_SCORE = AI_SCORE_MEDIUM_THRESHOLD
MIN_TEMPLATE_SAMPLE_SCORE = AI_SCORE_HIGH_THRESHOLD
MIN_MEAN_SEPARATION = 30.0


def run_evals(cases_path: Path | None = None) -> dict:
    p = cases_path or (Path(__file__).parent / "cases.json")
    cases = json.loads(p.read_text(encoding="utf-8"))
    det = AIPatternDetector()
    fb = FeedbackGenerator()

    natural_scores = [det.generate_report(t)["summary"]["ai_score"] for t in cases["natural_samples"]]
    template_scores = [det.generate_report(t)["summary"]["ai_score"] for t in cases["template_samples"]]
    n_mean = round(sum(natural_scores) / len(natural_scores), 2)
    t_mean = round(sum(template_scores) / len(template_scores), 2)
    separation = round(t_mean - n_mean, 2)

    checks = []

    def check(name: str, ok: bool, detail: str):
        checks.append({"name": name, "passed": bool(ok), "detail": detail})

    check(
        "natural_each_below_threshold",
        all(s < MAX_NATURAL_SAMPLE_SCORE for s in natural_scores),
        f"natural scores={natural_scores}, all must be < {MAX_NATURAL_SAMPLE_SCORE}",
    )
    check(
        "natural_mean_below_threshold",
        n_mean < MAX_NATURAL_MEAN_SCORE,
        f"natural mean={n_mean}, must be < {MAX_NATURAL_MEAN_SCORE}",
    )
    check(
        "template_each_at_or_above_high_threshold",
        all(s >= MIN_TEMPLATE_SAMPLE_SCORE for s in template_scores),
        f"template scores={template_scores}, all must be >= {MIN_TEMPLATE_SAMPLE_SCORE}",
    )
    check(
        "template_vs_natural_separation",
        separation >= MIN_MEAN_SEPARATION,
        f"separation={separation} (template mean {t_mean} - natural mean {n_mean}), must be >= {MIN_MEAN_SEPARATION}",
    )

    # Whitelist auto-fix on natural text must preserve fact anchors and only touch whitespace
    natural_autofix_safe = True
    for t in cases["natural_samples"]:
        try:
            fixed, _ = fb.apply_auto_fixes(t, [{"issue_type": "mixed_spacing", "auto_fixable": True}])
            if not compare_anchors(t, fixed).passed:
                natural_autofix_safe = False
        except Exception:
            natural_autofix_safe = False
    check("natural_autofix_anchor_safe", natural_autofix_safe, "whitelist auto-fix on natural samples never breaks fact anchors")

    # Rewrite fidelity pairs (note: first fixture entry is intentionally adversarial or expected flag)
    pair_results = []
    for pair in cases["rewrite_pairs"]:
        if "note" in pair:
            # Skip explanatory placeholder entry in scoring; explicit cases below cover the intent.
            continue
        r = compare_anchors(pair["original"], pair["revised"])
        ok = r.passed == pair["expect_pass"]
        pair_results.append({"name": pair["name"], "passed": ok, "expect_pass": pair["expect_pass"], "got_pass": r.passed, "summary": r.summary_text()})
    check(
        "rewrite_pairs_expected_outcomes",
        all(x["passed"] for x in pair_results),
        f"{sum(x['passed'] for x in pair_results)}/{len(pair_results)} pairs matched expected pass/fail",
    )

    passed = all(c["passed"] for c in checks)
    return {
        "passed": passed,
        "metrics": {
            "natural_scores": natural_scores,
            "natural_mean": n_mean,
            "template_scores": template_scores,
            "template_mean": t_mean,
            "mean_separation": separation,
        },
        "checks": checks,
        "pair_results": pair_results,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="运行表达保真与误伤评测门禁")
    parser.add_argument("--json", dest="json_out", help="保存评测结果 JSON 的路径")
    args = parser.parse_args(argv)
    result = run_evals()
    print(f"评测总体结果：{'PASS ✅' if result['passed'] else 'FAIL ❌'}")
    m = result["metrics"]
    print(f"自然段均值 {m['natural_mean']}（各段 {m['natural_scores']}） vs 模板段均值 {m['template_mean']}，分离度 {m['mean_separation']}")
    for c in result["checks"]:
        print(f"  [{'PASS' if c['passed'] else 'FAIL'}] {c['name']}: {c['detail']}")
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
