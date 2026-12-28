#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE

"""统一检测引擎的兼容层（v2.0）。

历史上本文件维护了一套独立的 RuleBasedDetector / StatisticalDetector /
LinguisticDetector / FusionEngine（1151 行），导致与 detect_ai_patterns.py
分数口径不一致、正则重复维护、直接脚本调用 ModuleNotFoundError。

现在底层只运行 scripts.detect_ai_patterns.AIPatternDetector 一套管线；
本模块保留原有的类名与函数签名，方便已有调用方与脚本平滑迁移。

命令行（任意工作目录可直接运行）：
    python3 scripts/multi_detector.py input.txt -o report.md
    python3 scripts/multi_detector.py input.txt --format json -o detection.json
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from enum import Enum
import json
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from scripts.detect_ai_patterns import (  # noqa: E402
    AI_SCORE_HIGH_THRESHOLD,
    AI_SCORE_MEDIUM_THRESHOLD,
    CHAIN_ANALYZER_LABEL,
    PROSE_ANALYZER_LABEL,
    AIPatternDetector,
    format_markdown_report,
)
from scripts.rule_loader import load_rules  # noqa: E402


class DetectionMethod(Enum):
    RULE_BASED = "rule_based"
    STATISTICAL = "statistical"
    LINGUISTIC = "linguistic"
    HYBRID = "hybrid"


@dataclass
class DetectionResult:
    method: DetectionMethod
    ai_probability: float  # 兼容字段：启发式分数 / 100，非统计概率
    confidence: float
    features: Dict
    issues: List[Dict]
    suggestions: List[str]


@dataclass
class FusionResult:
    final_probability: float  # 兼容字段：ai_score / 100
    method_results: List[DetectionResult]
    consensus_level: str
    dominant_features: List[str]
    priority_fixes: List[Dict]
    humanization_score: float = 0.0  # 定义为 1 - final_probability，二者之和恒为 1
    mba_suggestions: List[str] = field(default_factory=list)
    modify_plan: List[Dict] = field(default_factory=list)
    report: Dict = field(default_factory=dict)


def _match_to_issue(m) -> Dict[str, Any]:
    if isinstance(m, dict):
        d = m
    else:
        d = {
            "pattern_type": m.pattern_type,
            "line_number": m.line_number,
            "content": m.content,
            "weight": m.weight,
            "suggestion": m.suggestion,
            "severity": m.severity,
        }
    return {
        "type": d.get("pattern_type", ""),
        "line": d.get("line_number", 1) or 1,
        "content": d.get("content", ""),
        "weight": d.get("weight", 0.5),
        "suggestion": d.get("suggestion", ""),
        "severity": d.get("severity", "medium"),
    }


def _priority_fixes_from_plan(modify_plan: List[Dict]) -> List[Dict]:
    fixes = []
    for entry in modify_plan:
        fixes.append(
            {
                "issue_type": entry["analyzer_id"],
                "count": entry.get("count", 1),
                "line": entry.get("line_number", 0),
                "example": entry.get("evidence", "")[:50],
                "suggestion": entry.get("suggestion", ""),
                "priority": entry.get("severity", "medium"),
            }
        )
    return fixes


def _chapter_suggestions(report: Dict) -> List[str]:
    advice = report.get("chapter_specific_advice") or ""
    parts = [p.strip() for p in advice.split("；") if p.strip()]
    return parts or [advice] if advice else []


class RuleBasedDetector:
    """基于共享 TOML 正则规则的检测器（与主检测器同源）。"""

    def __init__(self, rule_path=None):
        self.rule_path = rule_path
        self._detector = AIPatternDetector(rule_path=rule_path)
        self.patterns = self._detector.patterns

    def detect(self, text: str) -> DetectionResult:
        ms = self._detector.detect_regex_matches(text)
        issues = [_match_to_issue(m) for m in ms]
        # v2.5: score only expression/structure matches; formatting goes to format_score.
        expression_ms = [m for m in ms if m.pattern_type not in self._detector.formatting_ids]
        score = self._detector._calculate_ai_score(expression_ms, len(text))
        suggestions = list(dict.fromkeys(m.suggestion for m in ms if m.suggestion))
        return DetectionResult(
            method=DetectionMethod.RULE_BASED,
            ai_probability=round(min(100.0, score) / 100.0, 4),
            confidence=0.8,
            features={"rule_match_count": len(ms), "ai_score": score},
            issues=issues,
            suggestions=suggestions,
        )


class StatisticalDetector:
    """散文结构与语义链统计指标的兼容视图（与主检测器同源，单次计算）。"""

    def __init__(self, rule_path=None):
        self._detector = AIPatternDetector(rule_path=rule_path)

    def detect(self, text: str) -> DetectionResult:
        report = self._detector.generate_report(text)
        return self.result_from_report(report)

    @staticmethod
    def result_from_report(report: Dict) -> DetectionResult:
        metrics = report.get("metrics", {})
        features: Dict[str, Any] = {}
        for k, v in metrics.items():
            features[k] = v
            if not k.startswith("chain_") and k not in ("evidence_chain_completeness", "cross_section_problem_trace"):
                features[f"prose_{k}"] = v
        features["sentence_std_dev"] = metrics.get("sentence_length_std", metrics.get("sentence_std", 0))
        features["vocabulary_ttr"] = metrics.get("vocabulary_ttr", 0)

        issues = [
            _match_to_issue(m)
            for m in report.get("matches", [])
            if m.get("pattern_name") in (PROSE_ANALYZER_LABEL, CHAIN_ANALYZER_LABEL)
        ]
        ai_score = report.get("summary", {}).get("ai_score", 0.0)
        return DetectionResult(
            method=DetectionMethod.STATISTICAL,
            ai_probability=round(min(100.0, ai_score) / 100.0, 4),
            confidence=0.7,
            features=features,
            issues=issues,
            suggestions=list(dict.fromkeys(i["suggestion"] for i in issues if i.get("suggestion"))),
        )


class LinguisticDetector:
    """语言类规则视图：直接使用 rules/categories/language.toml，不再硬编码冲突词表。"""

    def __init__(self):
        rules = load_rules(include_groups=["language"])
        self.language_ids = {c["id"] for c in rules.get("categories", [])}
        self._detector = AIPatternDetector()

    def detect(self, text: str) -> DetectionResult:
        ms = [m for m in self._detector.detect_regex_matches(text) if m.pattern_type in self.language_ids]
        issues = [_match_to_issue(m) for m in ms]
        score = self._detector._calculate_ai_score(ms, len(text))
        return DetectionResult(
            method=DetectionMethod.LINGUISTIC,
            ai_probability=round(min(100.0, score) / 100.0, 4),
            confidence=0.75,
            features={"language_issue_count": len(issues)},
            issues=issues,
            suggestions=list(dict.fromkeys(m.suggestion for m in ms if m.suggestion)),
        )


class FusionEngine:
    """统一检测引擎的兼容封装：单次运行 AIPatternDetector，输出一致的评分。"""

    def __init__(self, rule_path=None):
        self.detector = AIPatternDetector(rule_path=rule_path)
        # 保留属性以兼容外部代码读取；内部不再做三套分数的加权拼盘。
        self.weights = {"unified": 1.0}

    def detect(self, text: str, report: Optional[Dict] = None) -> FusionResult:
        if report is None:
            report = self.detector.generate_report(text)
        ai_score = float(report["summary"]["ai_score"])
        ratio = round(min(100.0, max(0.0, ai_score)) / 100.0, 3)
        modify_plan = report.get("modify_plan", [])
        priority_fixes = _priority_fixes_from_plan(modify_plan)

        # method_results 保留 rule / statistical 两个通道供旧代码读取，分数口径一致。
        regex_ms = self.detector.detect_regex_matches(text)
        rule_issues = [_match_to_issue(m) for m in regex_ms]
        rule_result = DetectionResult(
            method=DetectionMethod.RULE_BASED,
            ai_probability=ratio,
            confidence=0.8,
            features={"rule_match_count": len(rule_issues), "ai_score": ai_score},
            issues=rule_issues,
            suggestions=list(dict.fromkeys(i["suggestion"] for i in rule_issues if i["suggestion"])),
        )
        stat_result = StatisticalDetector.result_from_report(report)

        return FusionResult(
            final_probability=ratio,
            method_results=[rule_result, stat_result],
            consensus_level="high" if ai_score > 0 or not report["matches"] else "medium",
            dominant_features=[t for t in report.get("issue_types", {})][:10],
            priority_fixes=priority_fixes,
            humanization_score=round(1.0 - ratio, 3),
            mba_suggestions=_chapter_suggestions(report),
            modify_plan=modify_plan,
            report=report,
        )


def generate_modification_plan(fusion_result: FusionResult, text: str) -> Dict:
    ratio = float(fusion_result.final_probability)
    score_100 = round(ratio * 100.0, 1)
    if score_100 >= AI_SCORE_HIGH_THRESHOLD:
        risk_level, strategy, est = "high", "深度改写 - 重构论证表达与证据锚点", "2-3小时"
        steps = [
            "1. 优先处理 high_risk_annotations 中的高风险句子",
            "2. 打破模板化三段式与连接词堆砌，按论证自然衔接",
            "3. 为笼统判断补充已有的真实数据与来源（不得编造新数据）",
            "4. 改写后运行 fact_guard 校验所有数字、引用与图表编号未丢失",
        ]
    elif score_100 >= AI_SCORE_MEDIUM_THRESHOLD:
        risk_level, strategy, est = "medium", "中度修改 - 针对性优化", "1-2小时"
        steps = [
            "1. 处理 modify_plan 中排序靠前的规则与结构问题",
            "2. 精简冗余套话与机械连接词，调整长短句节奏",
            "3. 核对改后文本的事实锚点与引用完整性",
        ]
    else:
        risk_level, strategy, est = "low", "轻度润色 - 细节优化", "30分钟以内"
        steps = [
            "1. 处理残留的少量格式与措辞问题",
            "2. 通读确认自然度与作者本人表达习惯一致",
        ]

    return {
        "ai_score": score_100,
        "score_ratio": ratio,
        "risk_level": risk_level,
        "modification_strategy": strategy,
        "steps": steps,
        "estimated_time": est,
        "priority_fixes": fusion_result.priority_fixes,
        "modify_plan": fusion_result.modify_plan,
        "mba_specific_suggestions": fusion_result.mba_suggestions,
        "evaluation_criteria": {
            "rule_density_score": {
                "description": "启发式规则命中密度分（0-100），非知网 AIGC 概率",
                "current": score_100,
            },
            "fact_anchor_preservation": {
                "target": "100% 硬锚点保留",
                "description": "改写后须通过 scripts/fact_guard.py 校验",
            },
        },
    }


def format_enhanced_report(fusion_result: FusionResult, text: str) -> str:
    if fusion_result.report:
        return format_markdown_report(fusion_result.report)
    ratio = fusion_result.final_probability
    lines = [
        "# AI 写作特征检测报告",
        "",
        f"- 规则密度分（ai_score）: {ratio * 100:.1f}/100",
        f"- 人类化余量（1 - 分数比值）: {fusion_result.humanization_score:.2f}",
        "",
        "## 优先修改建议",
        "",
    ]
    for fix in fusion_result.priority_fixes[:20]:
        lines.append(f"- [{fix.get('priority')}] `{fix.get('issue_type')}`: {fix.get('suggestion')}（示例：{fix.get('example')}）")
    return "\n".join(lines) + "\n"


def _envelope_dict(fusion_result: FusionResult, plan: Dict) -> Dict[str, Any]:
    rep = fusion_result.report or {}
    fr = {
        "final_probability": fusion_result.final_probability,
        "humanization_score": fusion_result.humanization_score,
        "consensus_level": fusion_result.consensus_level,
        "dominant_features": fusion_result.dominant_features,
        "priority_fixes": fusion_result.priority_fixes,
        "mba_suggestions": fusion_result.mba_suggestions,
        "modify_plan": fusion_result.modify_plan,
        "method_results": [
            {
                "method": r.method.value,
                "ai_probability": r.ai_probability,
                "confidence": r.confidence,
                "features": r.features,
                "issues_count": len(r.issues),
                "issues": r.issues[:50],
            }
            for r in fusion_result.method_results
        ],
    }
    return {
        "schema_version": rep.get("schema_version", "2.0"),
        "summary": rep.get("summary", {}),
        "matches": rep.get("matches", []),
        "modify_plan": fusion_result.modify_plan,
        "high_risk_annotations": rep.get("high_risk_annotations", []),
        "metrics": rep.get("metrics", {}),
        "fusion_result": fr,
        "modification_plan": plan,
    }


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="多维度 AI 特征检测（统一引擎兼容入口）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "示例:\n"
            "  python3 scripts/multi_detector.py input.txt -o report.md\n"
            "  python3 scripts/multi_detector.py input.txt -f json -o detection.json\n"
            "  python3 scripts/feedback_generator.py detection.json -t input.txt -o feedback.md\n"
        ),
    )
    parser.add_argument("input_file", help="输入文本文件路径")
    parser.add_argument("--output", "-o", help="输出报告路径")
    parser.add_argument("--plan", "-p", help="导出兼容的完整 JSON 结果（可直接传给 feedback_generator）")
    parser.add_argument("--interactive", "-i", action="store_true", help="终端逐条查看建议（仅交互式终端有效）")
    parser.add_argument("--format", "-f", choices=["json", "markdown"], default=None, help="输出格式（默认按输出扩展名，缺省 markdown）")
    args = parser.parse_args(argv)

    try:
        text = Path(args.input_file).read_text(encoding="utf-8")
    except Exception as e:
        print(f"错误: 无法读取文件 {args.input_file} - {e}", file=sys.stderr)
        return 1

    engine = FusionEngine()
    report = engine.detector.generate_report(text)
    fusion_result = engine.detect(text, report=report)
    plan = generate_modification_plan(fusion_result, text)
    envelope = _envelope_dict(fusion_result, plan)

    fmt = args.format
    if fmt is None:
        fmt = "json" if (args.output and args.output.lower().endswith(".json")) else "markdown"

    output_str = json.dumps(envelope, ensure_ascii=False, indent=2) if fmt == "json" else format_enhanced_report(fusion_result, text)
    if args.output:
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output).write_text(output_str, encoding="utf-8")
        print(f"✅ 检测报告已保存至: {args.output}")
    else:
        print(output_str)

    if args.plan:
        Path(args.plan).parent.mkdir(parents=True, exist_ok=True)
        Path(args.plan).write_text(json.dumps(envelope, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"✅ 检测结果 JSON 已保存至: {args.plan}")

    s = report["summary"]
    print(
        f"AI 特征分数: {s['ai_score']}/100（风险 {s['risk_level']}） | 问题 {s['total_issues']} 条 "
        f"| 规则密度分与 1-humanization_score 口径一致",
        file=sys.stderr,
    )

    if args.interactive and sys.stdin.isatty():
        for idx, fix in enumerate(fusion_result.priority_fixes[:10], 1):
            print(f"\n{idx}. [{fix['priority']}] {fix['issue_type']} — {fix['suggestion']}")
            try:
                input("按回车继续，Ctrl+D 退出… ")
            except EOFError:
                break
    return 0


if __name__ == "__main__":
    sys.exit(main())
