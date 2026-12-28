#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE

"""改写反馈生成器（v2.0）。

消费统一检测报告 JSON（或旧版融合结果 / 修改计划 JSON），产出人类可读的修改建议报告。
安全约束：
- 不认识的 JSON 结构直接报错退出（非 0），绝不静默输出「0.0% 低风险、0 问题」；
- --apply 只执行内置白名单空白修复（中英文/数字间多余空格、行尾空格、多余空行），
  不执行外部 JSON 传入的任意正则替换，永不删除词语；
- --apply 生成独立的 *_fixed.txt 文件，绝不覆盖原文件；写入前用 fact_guard 复核锚点。

用法：
    python3 scripts/feedback_generator.py report.json --text input.txt --output feedback.md
    python3 scripts/feedback_generator.py report.json --text input.txt --apply
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from scripts.rule_loader import iter_regex_categories  # noqa: E402
from scripts.fact_guard import compare_anchors  # noqa: E402
from scripts.detect_ai_patterns import (  # noqa: E402
    AI_SCORE_HIGH_THRESHOLD,
    AI_SCORE_MEDIUM_THRESHOLD,
)


@dataclass
class ModificationRule:
    issue_type: str
    pattern: str
    replacement: str
    description: str
    priority: str


# 仅允许纯空白字符调整的规则（无词语增删，绝不改动数字与引用）。
_AUTO_FIX_SUBPATTERNS: Dict[str, List[tuple[str, str]]] = {
    "mixed_spacing": [
        (r"([\u4e00-\u9fff])[ \t]+([A-Za-z0-9])", r"\1\2"),
        (r"([\u4e00-\u9fff])[ \t]+([图表])", r"\1\2"),
        (r"([A-Za-z0-9%％)\]）】])[ \t]+([\u4e00-\u9fff])", r"\1\2"),
        (r"([\u4e00-\u9fff])[ \t]+([（(【\[])", r"\1\2"),
        (r"([（(【\[])[ \t]+([A-Za-z0-9])", r"\1\2"),
        (r"([A-Za-z0-9%％])[ \t]+([)）\]】])", r"\1\2"),
        (r"([）)\]】])[ \t]+([\u4e00-\u9fff])", r"\1\2"),
        (r"(\d)[ \t]+([%％])", r"\1\2"),
    ],
    # Statistical operators: M = 3.263 -> M=3.263, p < 0.05 -> p<0.05, N = 120 -> N=120
    "stat_symbol_spacing": [
        (r"([A-Za-z0-9\u03b1-\u03c9\u0391-\u03a9%％])[ \t]+([=＝])[ \t]*", r"\1\2"),
        (r"([A-Za-z0-9\u03b1-\u03c9\u0391-\u03a9%％])[ \t]*([=＝])[ \t]+", r"\1\2"),
        (r"([A-Za-z0-9\u03b1-\u03c9\u0391-\u03a9%％])[ \t]+([<>≤≥±])[ \t]*", r"\1\2"),
        (r"([A-Za-z0-9\u03b1-\u03c9\u0391-\u03a9%％])[ \t]*([<>≤≥±])[ \t]+", r"\1\2"),
    ],
}

_RISK_LABEL = {"high": "🔴 高风险", "medium": "🟡 中风险", "low": "🟢 低风险"}


def _risk_from_score(score_100: float) -> str:
    return (
        "high" if score_100 >= AI_SCORE_HIGH_THRESHOLD
        else "medium" if score_100 >= AI_SCORE_MEDIUM_THRESHOLD
        else "low"
    )


def _score_from_items(items: List[Dict], text_length: int) -> float:
    if not items:
        return 0.0
    weights = {"high": 3.0, "medium": 2.0, "low": 1.0}
    w = sum(weights.get(i.get("severity", i.get("priority", "medium")), 2.0) * float(i.get("weight", 0.6)) for i in items)
    return round(min(100.0, (w / max(text_length, 100) / 100.0) * 10.0), 1)


class FeedbackGenerator:
    """把检测报告整理成按优先级排列的修改清单与安全格式修复。"""

    def __init__(self):
        self.modification_rules = self._load_modification_rules()

    def _load_modification_rules(self) -> Dict[str, ModificationRule]:
        """从共享 TOML 构建规则元数据（唯一规则源，不再硬编码第二套正则）。"""
        rules: Dict[str, ModificationRule] = {}
        for cat in iter_regex_categories():
            cid = cat["id"]
            pats = cat.get("regex_patterns") or []
            if not pats:
                continue
            principles = cat.get("rewrite_principles") or []
            rules[cid] = ModificationRule(
                issue_type=cid,
                pattern="|".join(f"(?:{p})" for p in pats),
                replacement="",  # 非空 replacement 不再作为自动修复依据；见 _AUTO_FIX_SUBPATTERNS
                description="；".join(principles) or cat.get("description", ""),
                priority=cat.get("severity", "medium"),
            )
        # mixed_spacing 标注其可机械修复的替换串（仅用于展示，实际执行走白名单）
        for _auto_id in _AUTO_FIX_SUBPATTERNS:
            if _auto_id in rules:
                rules[_auto_id].replacement = r"\1\2"
        return rules

    def _rule_meta(self, issue_type: str, fallback_suggestion: str = "", fallback_priority: str = "medium") -> ModificationRule:
        rule = self.modification_rules.get(issue_type)
        if rule:
            return rule
        return ModificationRule(
            issue_type=issue_type,
            pattern="",
            replacement="",
            description=fallback_suggestion or "按上下文进行针对性改写",
            priority=fallback_priority if fallback_priority in ("high", "medium", "low") else "medium",
        )

    def _normalize_input(self, detection_result: Any, text: str) -> tuple[List[Dict], float, List[Dict], str]:
        """Return (items, ai_score_100, modify_plan, estimated_time).

        Raises ValueError for unrecognized shapes so callers never get a fake 0% pass.
        """
        if not isinstance(detection_result, dict):
            raise ValueError(f"检测报告必须是 JSON 对象（dict），收到 {type(detection_result).__name__}")

        # Case A: 统一报告（detect_ai_patterns 或新版 multi_detector 输出均含顶层 matches）
        if "matches" in detection_result:
            raw_matches = detection_result.get("matches") or []
            summary = detection_result.get("summary") or {}
            items = []
            for m in raw_matches:
                if not isinstance(m, dict):
                    continue
                items.append(
                    {
                        "issue_type": m.get("pattern_type") or m.get("pattern_name", "unknown"),
                        "line": m.get("line_number", 0) or 0,
                        "content": m.get("content", ""),
                        "context": m.get("context", ""),
                        "suggestion": m.get("suggestion", ""),
                        "severity": m.get("severity", "medium"),
                        "weight": m.get("weight", 0.5),
                        "count": 1,
                    }
                )
            ai_score = summary.get("ai_score")
            if ai_score is None:
                ai_score = _score_from_items(items, len(text))
            modify_plan = detection_result.get("modify_plan") or []
            return items, float(ai_score), modify_plan, self._estimate_time(float(ai_score))

        # Case B / C: 旧版 fusion_result / modification_plan 信封，或单独的 plan.json（含 priority_fixes）
        fr = detection_result.get("fusion_result") or {}
        mp = detection_result.get("modification_plan") or {}
        priority_fixes = (
            detection_result.get("priority_fixes")
            or mp.get("priority_fixes")
            or fr.get("priority_fixes")
            or []
        )
        mod_plan_rows = detection_result.get("modify_plan") or mp.get("modify_plan") or []

        if not priority_fixes and not mod_plan_rows and "modification_plan" not in detection_result and "fusion_result" not in detection_result:
            raise ValueError(
                "无法识别的检测报告格式：未找到 matches / fusion_result / modification_plan / priority_fixes。"
                "请传入 detect_ai_patterns.py（或 multi_detector.py --format json）生成的完整 JSON 报告，"
                "不要传 Markdown 报告或部分字段。"
            )

        items: List[Dict] = []
        for fix in priority_fixes:
            if not isinstance(fix, dict):
                continue
            cnt = max(1, int(fix.get("count", 1)))
            sev = fix.get("priority") or fix.get("severity") or "medium"
            items.append(
                {
                    "issue_type": fix.get("issue_type", "unknown"),
                    "line": fix.get("line", 0) or 0,
                    "content": fix.get("example", ""),
                    "context": fix.get("example", ""),
                    "suggestion": fix.get("suggestion", ""),
                    "severity": sev,
                    "weight": {"high": 0.8, "medium": 0.6, "low": 0.4}.get(sev, 0.5),
                    "count": cnt,
                }
            )
        # 若 priority_fixes 为空但 modify_plan 有内容（如空报告）也纳入
        if not items and mod_plan_rows:
            for row in mod_plan_rows:
                items.append(
                    {
                        "issue_type": row.get("analyzer_id", "unknown"),
                        "line": row.get("line_number", 0) or 0,
                        "content": row.get("evidence", ""),
                        "context": row.get("evidence", ""),
                        "suggestion": row.get("suggestion", ""),
                        "severity": row.get("severity", "medium"),
                        "weight": 0.6,
                        "count": int(row.get("count", 1) or 1),
                    }
                )

        ai_score = fr.get("final_probability")
        if ai_score is not None:
            ai_score = float(ai_score) * 100.0
        else:
            mp_score = detection_result.get("ai_score") if "modification_plan" not in detection_result else mp.get("ai_score")
            if mp_score is None:
                mp_score = detection_result.get("ai_score")
            if mp_score is not None and float(mp_score) <= 1.0 and items:
                mp_score = float(mp_score) * 100.0
            ai_score = float(mp_score) if mp_score is not None else _score_from_items(items, len(text))
            if items and ai_score == 0.0:
                ai_score = _score_from_items(items, len(text))

        est = mp.get("estimated_time") or self._estimate_time(float(ai_score))
        return items, float(ai_score), mod_plan_rows, est

    @staticmethod
    def _estimate_time(ai_score: float) -> str:
        return (
            "2-3小时" if ai_score >= AI_SCORE_HIGH_THRESHOLD
            else "1-2小时" if ai_score >= AI_SCORE_MEDIUM_THRESHOLD
            else "30分钟以内"
        )

    def generate_feedback(self, detection_result: Dict, text: str) -> Dict:
        items, ai_score, modify_plan, estimated_time = self._normalize_input(detection_result, text)
        risk_level = _risk_from_score(ai_score)

        # 按 issue_type 聚合展示，但保留真实命中总数（不因聚合而少报问题）。
        groups: Dict[str, List[Dict]] = {}
        order: List[str] = []
        sev_rank = {"high": 0, "medium": 1, "low": 2}
        for it in items:
            t = it["issue_type"]
            if t not in groups:
                groups[t] = []
                order.append(t)
            groups[t].append(it)

        priority_rank = {"high": 0, "medium": 1, "low": 2}
        order.sort(
            key=lambda t: (
                min(priority_rank.get(g.get("severity", "medium"), 1) for g in groups[t]),
                -sum(g.get("count", 1) for g in groups[t]),
                groups[t][0].get("line", 0),
            )
        )

        modifications: List[Dict] = []
        before_after_examples: List[Dict] = []
        example_by_type = {
            row.get("analyzer_id"): row.get("before_after_example")
            for row in modify_plan
            if isinstance(row, dict) and row.get("before_after_example")
        }

        for t in order:
            group = groups[t]
            meta = self._rule_meta(t, group[0].get("suggestion", ""), group[0].get("severity", "medium"))
            # 取该组内最严重等级作为优先级
            best_sev = min(group, key=lambda g: sev_rank.get(g.get("severity", "medium"), 1)).get("severity", meta.priority)
            auto_fixable = t in _AUTO_FIX_SUBPATTERNS
            total_count = sum(g.get("count", 1) for g in group)
            examples = []
            for g in group[:5]:
                examples.append(
                    {
                        "line": g.get("line", 0),
                        "original": (g.get("content") or "")[:60],
                        "context": (g.get("context") or "")[:80],
                    }
                )
            manual_steps = self._generate_manual_steps(t, meta.description)
            modifications.append(
                {
                    "issue_type": t,
                    "name": t if meta.issue_type == t and t not in self.modification_rules else meta.issue_type,
                    "description": meta.description or group[0].get("suggestion", ""),
                    "priority": best_sev,
                    "count": total_count,
                    "auto_fixable": auto_fixable,
                    # 兼容字段：仅 mixed_spacing 有非空 replacement 展示，apply_auto_fixes 不读它
                    "pattern": meta.pattern if auto_fixable else None,
                    "replacement": meta.replacement if auto_fixable else None,
                    "matches": examples,
                    "manual_steps": manual_steps,
                }
            )
            if t in example_by_type and example_by_type[t]:
                before_after_examples.append(example_by_type[t])

        stats = {
            "auto_fixable_count": sum(m["count"] for m in modifications if m["auto_fixable"]),
            "manual_fix_count": sum(m["count"] for m in modifications if not m["auto_fixable"]),
            "priority_distribution": {
                p: sum(m["count"] for m in modifications if m["priority"] == p) for p in ("high", "medium", "low")
            },
        }

        return {
            "summary": {
                "ai_probability": round(ai_score / 100.0, 3),
                "ai_score": round(ai_score, 1),
                "risk_level": risk_level,
                "total_issues": sum(m["count"] for m in modifications),
                "estimated_time": estimated_time,
                "statistics": stats,
            },
            "modifications": modifications,
            "chapter_specific": self._chapter_feedback(text),
            "before_after_examples": before_after_examples[:5],
            "quick_fixes": [m for m in modifications if m["priority"] == "high" and m["auto_fixable"]],
            "deep_rewrites": [m for m in modifications if m["priority"] == "high" and not m["auto_fixable"]],
        }

    def _chapter_feedback(self, text: str) -> Dict:
        if not text.strip():
            return {}
        from scripts.detect_ai_patterns import AIPatternDetector

        det = AIPatternDetector()
        ch = det.analyze_chapter_type(text)
        advice = det._get_chapter_advice(ch)
        return {"detected_chapter": ch, "improvement_strategy": advice, "common_issues": [], "name": ch}

    def _generate_manual_steps(self, issue_type: str, description: str) -> List[str]:
        if issue_type in _AUTO_FIX_SUBPATTERNS:
            return ["可使用 --apply 自动清理多余空格，或手动删除中英文/数字之间的空格"]
        steps = [s.strip() for s in description.split("；") if s.strip()]
        return steps[:3] or ["结合上下文改写该句，保留原有数据、观点与引用，不编造新事实"]

    def apply_auto_fixes(self, text: str, modifications: List[Dict]) -> tuple[str, List[Dict]]:
        """只执行内置白名单格式规则，并验证事实锚点 100% 不变。"""
        requested = {
            m.get("issue_type")
            for m in (modifications or [])
            if isinstance(m, dict) and m.get("auto_fixable") and m.get("issue_type") in _AUTO_FIX_SUBPATTERNS
        }
        # 没有报告 modifications 时不擅自全量改；只有明确要求时执行对应规则。
        fixed_text = text
        applied_fixes = []
        for rule_id in sorted(requested):
            for pattern, repl in _AUTO_FIX_SUBPATTERNS[rule_id]:
                new_text, n = re.subn(pattern, repl, fixed_text)
                if n > 0 and new_text != fixed_text:
                    applied_fixes.append({"issue_type": rule_id, "pattern": pattern, "count": n})
                    fixed_text = new_text

        # 行尾空格与 3 个以上连续换行属于纯排版空白，不改动任何字符内容
        if requested:
            before_ws = fixed_text
            fixed_text = re.sub(r"[ \t]+\n", "\n", fixed_text)
            fixed_text = re.sub(r"\n{3,}", "\n\n", fixed_text)
            if fixed_text != before_ws:
                applied_fixes.append({"issue_type": "whitespace_cleanup", "pattern": "trailing spaces / 3+ newlines", "count": 1})

        check = compare_anchors(text, fixed_text)
        if not check.passed:
            # 理论上纯空白调整不会动锚点；一旦校验不通过，拒绝输出改动后的文本。
            raise RuntimeError(f"自动格式修复后事实锚点校验未通过，已拒绝写入：{check.summary_text()}")
        return fixed_text, applied_fixes

    def export_modifications(self, feedback: Dict, output_path: str) -> None:
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        Path(output_path).write_text(json.dumps(feedback, ensure_ascii=False, indent=2), encoding="utf-8")

    def format_feedback_report(self, feedback: Dict) -> str:
        s = feedback["summary"]
        risk_label = _RISK_LABEL.get(s["risk_level"], str(s["risk_level"]))
        out = [
            "# AI 检测反馈与修改建议报告",
            "",
            "> 说明：以下分数为规则命中密度启发式分（0–100），不代表知网等平台的 AIGC 检测概率。",
            "",
            "## 检测摘要",
            "",
            f"- **规则密度分**: {s.get('ai_score', round(s['ai_probability'] * 100, 1))}/100",
            f"- **风险等级**: {risk_label}",
            f"- **发现问题数**: {s['total_issues']}",
            f"- **预计修改时间**: {s['estimated_time']}",
            "",
            "## 快速修复（可自动处理）",
            "",
        ]
        quick = [m for m in feedback["modifications"] if m.get("auto_fixable")]
        if not quick:
            out.append("暂无可自动安全处理的纯格式问题。")
        for m in quick:
            out.append(f"- **{m['issue_type']}**（{m.get('count', len(m['matches']))} 处）：{m['description']}")

        out += ["", "## 深度改写（需手动处理）", ""]
        manual = [m for m in feedback["modifications"] if not m.get("auto_fixable")]
        if not manual:
            out.append("未检出需手动改写的规则问题。")
        for m in manual:
            cnt = m.get("count", len(m["matches"]))
            out.append(f"### [{m['priority'].upper()}] {m['issue_type']}（{cnt} 处）")
            out.append(f"- 建议：{m['description']}")
            if m["matches"]:
                locs = ", ".join(f"L{e['line']}" for e in m["matches"][:3] if e.get("line"))
                sample = m["matches"][0].get("context") or m["matches"][0].get("original") or ""
                out.append(f"- 位置：{locs or '见原报告'} | 示例：`{sample}`")
            if m.get("manual_steps"):
                out.append("- 操作要点：" + "；".join(m["manual_steps"]))
            out.append("")

        if feedback.get("before_after_examples"):
            out += ["## 修改示例（参考，不照抄）", ""]
            for ex in feedback["before_after_examples"]:
                out.append(f"- 原：{ex.get('before', '')}\n  改：{ex.get('after', '')}")
            out.append("")

        cs = feedback.get("chapter_specific") or {}
        if cs:
            out += [
                "## 章节特定建议",
                "",
                f"- **检测章节类型**: {cs.get('detected_chapter', cs.get('name', ''))}",
                f"- **建议**: {cs.get('improvement_strategy', '')}",
                "",
            ]
        out += [
            "---",
            "*提醒：本报告只做表达与格式提示。选题、结构、证据链与学术判断请结合 `mba-thesis-writing-guidance` 及导师意见；改写后请运行 `scripts/fact_guard.py` 核对数字与引用。*",
            "",
        ]
        return "\n".join(out)


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="生成 AI 写作特征修改建议（兼容统一报告与旧版 JSON）")
    parser.add_argument("detection_result", help="检测结果 JSON 文件")
    parser.add_argument("--text", "-t", help="原始文本文件（--apply 时必填）")
    parser.add_argument("--apply", "-a", action="store_true", help="应用安全格式自动修复，另存为 *_fixed.txt")
    parser.add_argument("--export", "-e", help="导出修改建议 JSON 到指定路径")
    parser.add_argument("--output", "-o", help="输出报告路径（.json 结尾或 --format json 时写 JSON）")
    parser.add_argument("--format", "-f", choices=["json", "markdown"], default=None, help="输出格式（默认按输出扩展名）")
    args = parser.parse_args(argv)

    try:
        detection_result = json.loads(Path(args.detection_result).read_text(encoding="utf-8"))
    except Exception as e:
        print(f"错误: 无法解析检测报告 JSON {args.detection_result} - {e}", file=sys.stderr)
        return 2

    text = ""
    text_path = Path(args.text) if args.text else None
    if text_path:
        try:
            text = text_path.read_text(encoding="utf-8")
        except Exception as e:
            print(f"错误: 无法读取原文 {text_path} - {e}", file=sys.stderr)
            return 2

    if args.apply and text_path is None:
        print("错误: --apply 必须同时指定 --text 原始文本文件，已拒绝执行。", file=sys.stderr)
        return 2

    generator = FeedbackGenerator()
    try:
        feedback = generator.generate_feedback(detection_result, text)
    except ValueError as e:
        print(f"错误: {e}", file=sys.stderr)
        return 2

    if args.export:
        generator.export_modifications(feedback, args.export)
        print(f"✅ 修改建议已导出至: {args.export}")

    if args.apply and text_path is not None:
        fixed_text, applied = generator.apply_auto_fixes(text, feedback["modifications"])
        fixed_path = text_path.with_name(f"{text_path.stem}_fixed.txt")
        if fixed_path.resolve() == text_path.resolve():
            print("错误: 输出路径与输入文件相同，已拒绝覆盖原文。", file=sys.stderr)
            return 2
        fixed_path.write_text(fixed_text, encoding="utf-8")
        print(f"✅ 安全格式修复完成（{len(applied)} 项规则生效，事实锚点校验通过）: {fixed_path}")
        print("ℹ️  注意：--apply 只清理空格等机械格式，不会改写句式、替换或删除词语。")
        print("    需要真正改写正文时，请让宿主 Agent 按 report.json 的 high_risk_annotations / modify_plan 逐句改写，再用 fact_guard.py 校验。")

    fmt = args.format
    if fmt is None:
        fmt = "json" if (args.output and args.output.lower().endswith(".json")) else "markdown"
    report_str = json.dumps(feedback, ensure_ascii=False, indent=2) if fmt == "json" else generator.format_feedback_report(feedback)
    if args.output:
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output).write_text(report_str, encoding="utf-8")
        print(f"✅ 反馈报告已保存至: {args.output}")
    else:
        print(report_str)
    return 0


if __name__ == "__main__":
    sys.exit(main())
