#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE

"""统一检测入口：规则正则 + 散文结构统计 + 跨段语义链，一次扫描生成一份 JSON/Markdown 报告。

使用方法（在任意工作目录均可直接运行）：
    python3 scripts/detect_ai_patterns.py input.txt
    python3 scripts/detect_ai_patterns.py input.txt --output report.json
    python3 scripts/detect_ai_patterns.py input.txt --format markdown --output report.md

也可作为模块调用（项目根目录下）：
    python3 -m scripts.detect_ai_patterns input.txt --output report.json
"""

from __future__ import annotations

import argparse
from bisect import bisect_right
from collections import Counter
from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional

# Allow running this script directly from any cwd.
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from scripts.rule_loader import load_rule_index, load_rules  # noqa: E402
from scripts.analyzers import (  # noqa: E402
    build_modify_plan,
    run_prose_analyzers,
    run_semantic_chain_analyzers,
)
from scripts.analyzers.rewrite_planner import build_regex_modify_plan  # noqa: E402
from scripts.analyzers._types import AnalyzerIssue  # noqa: E402
from scripts.analyzers.cv_report import render_markdown as render_cv_report  # noqa: E402


SCHEMA_VERSION = "2.2"
PROSE_ANALYZER_LABEL = "结构统计"
CHAIN_ANALYZER_LABEL = "语义链统计"

_SEVERITY_WEIGHT = {"high": 3, "medium": 2, "low": 1}
_SEVERITY_RANK = {"high": 0, "medium": 1, "low": 2}

# v2.5 calibrated "AI expression trace" thresholds.
# Calibrated on 21 high-quality human-written MBA theses from the local
# human-writing-paper corpus (TNR 100%, Wilson 95% CI 84.5%-100%).
# Formatting categories (mixed_spacing etc.) are excluded from ai_score and
# reported separately in summary.format_score.
AI_SCORE_HIGH_THRESHOLD = 25.0
AI_SCORE_MEDIUM_THRESHOLD = 15.0
AI_SCORE_CALIBRATION_VERSION = "2.6.0"

# v2.6 negative-only calibration: analyzer matches normally carry weight 1.0.
# uniform_sentence_length fired on 97/100 human tuning theses and contributed
# ~5.6% of their score; its weight is down-weighted to leave false-positive headroom.
# Regex-category weights are stored in the TOML rule files themselves.
ANALYZER_WEIGHT_OVERRIDES = {
    "uniform_sentence_length": 0.4,
}


@dataclass
class PatternMatch:
    """统一的问题命中项（正则、散文统计、语义链共用同一结构）。"""

    pattern_name: str
    pattern_type: str
    line_number: int
    content: str
    suggestion: str
    severity: str  # high, medium, low
    context: str = ""
    char_start: int = -1
    char_end: int = -1
    weight: float = 0.5


@dataclass
class DetectionMetrics:
    parallel_structure_count: int = 0
    connector_density: float = 0.0
    sentence_length_std: float = 0.0
    first_person_ratio: float = 0.0


def _line_starts(text: str) -> list[int]:
    """1-based line lookup helper: line_starts[i] is start offset of line i+1."""
    starts = [0]
    for idx, ch in enumerate(text):
        if ch == "\n":
            starts.append(idx + 1)
    return starts


def _line_no_of(starts: list[int], offset: int) -> int:
    if offset < 0 or not starts:
        return 1
    return max(1, bisect_right(starts, offset))


def _estimate_issue_offset(issue: AnalyzerIssue, text: str, starts: list[int]) -> int:
    """Best-effort character offset for an analyzer issue (never hardcoded to 0)."""
    evidence = issue.evidence or ""
    # Quoted fragments inside evidence (e.g. 「原文片段」/'...') are literal text spans.
    for quoted in re.findall(r"[「『\"'“]([^」』\"'”\n]{2,40})[」』\"'”]", evidence):
        pos = text.find(quoted)
        if pos >= 0:
            return pos
    # Try the raw head of evidence before punctuation when it looks like source text.
    head = re.split(r"[：:，,（(]", evidence, maxsplit=1)[0].strip()
    if 4 <= len(head) <= 30 and not re.search(r"[A-Za-z0-9]=|Jaccard|CV=", head):
        pos = text.find(head)
        if pos >= 0:
            return pos
    # Paragraph locations map to non-empty lines when numeric.
    loc = issue.location or ""
    m = re.match(r"paragraph:(\d+)", loc)
    if m:
        target = int(m.group(1))
        non_empty = [m_line.start() for m_line in re.finditer(r"[^\n]+", text) if m_line.group(0).strip()]
        if non_empty:
            idx = min(max(target - 1, 0), len(non_empty) - 1)
            return non_empty[idx]
    return 0


def _paragraph_spans(text: str) -> list[tuple[int, int]]:
    """Return (start, end) char offsets of non-empty paragraphs (blank-line separated)."""
    spans: list[tuple[int, int]] = []
    pos = 0
    for m in list(re.finditer(r"\n[ \t]*\n", text)) + [None]:
        seg_end = m.start() if m else len(text)
        s, e = pos, seg_end
        while s < e and text[s].isspace():
            s += 1
        while e > s and text[e - 1].isspace():
            e -= 1
        if s < e:
            spans.append((s, e))
        if m:
            pos = m.end()
    return spans


def _build_paragraph_risk(
    text: str, matches: list["PatternMatch"], regex_ids: set[str], line_starts: list[int]
) -> list[dict]:
    """Per-paragraph regex rule-density ranking (local heuristic, NOT a CNKI result).

    Motivation: media reports around the 2026-10-24 CNKI V4.5 update say reports may
    flag text paragraph-by-paragraph, so a low global average can still hide a hot
    paragraph. Only regex matches with accurate char offsets are attributed here;
    document-level prose/chain stats stay in metrics.
    """
    spans = _paragraph_spans(text)
    regex_matches = [m for m in matches if m.pattern_type in regex_ids and m.char_start >= 0]
    out: list[dict] = []
    for idx, (s, e) in enumerate(spans, 1):
        within = [m for m in regex_matches if s <= m.char_start < e]
        char_count = e - s
        weighted = sum(_SEVERITY_WEIGHT.get(m.severity, 1) * max(0.0, m.weight) for m in within)
        density = round(min(100.0, weighted / (max(char_count, 100) / 100.0) * 10.0), 1) if within else 0.0
        # Local relative bands only (calibrated against evals/: natural prose scores
        # well below 30, template-heavy paragraphs sit in 30-100). NOT any platform threshold.
        if density >= 30.0:
            level = "high"
        elif density >= 15.0:
            level = "medium"
        elif density > 0:
            level = "low"
        else:
            level = "none"
        by_rule: dict[str, dict] = {}
        for m in within:
            item = by_rule.setdefault(
                m.pattern_type,
                {"pattern_type": m.pattern_type, "pattern_name": m.pattern_name, "count": 0, "weighted": 0.0},
            )
            item["count"] += 1
            item["weighted"] += _SEVERITY_WEIGHT.get(m.severity, 1) * max(0.0, m.weight)
        top_rules = sorted(by_rule.values(), key=lambda r: -r["weighted"])[:3]
        for r in top_rules:
            r["weighted"] = round(r["weighted"], 2)
        preview = re.sub(r"\s+", " ", text[s:e])[:48]
        out.append(
            {
                "index": idx,
                "line_start": _line_no_of(line_starts, s),
                "line_end": _line_no_of(line_starts, max(s, e - 1)),
                "char_start": s,
                "char_end": e,
                "char_count": char_count,
                "issue_count": len(within),
                "high_count": sum(1 for m in within if m.severity == "high"),
                "density_score": density,
                "density_level": level,
                "top_rules": top_rules,
                "preview": preview + ("…" if char_count > 48 else ""),
            }
        )
    return out


class AIPatternDetector:
    """单一检测器：一次加载规则、一次运行统计/链分析，产出全部视图。"""

    def __init__(self, rule_path=None):
        self.rules = load_rules(rule_path)
        # Which category ids belong to the "formatting" rule group (separate from AI expression).
        self.formatting_ids: set[str] = set()
        _rule_index = load_rule_index(rule_path)
        for _rf in _rule_index.get("rule_files", []):
            if _rf.get("id") == "formatting":
                self.formatting_ids.update(_rf.get("category_ids", []))
        self.patterns = self._load_patterns_from_rules(self.rules)
        self.chapter_patterns = self._load_chapter_patterns(self.rules)
        metrics = self.rules.get("metrics", {})
        self.connector_words = metrics.get("connector_words", [])
        self.first_person_patterns = metrics.get("first_person_patterns", [])
        self.parallel_patterns = metrics.get("parallel_patterns", [])
        self._compiled: list[tuple[str, dict, list[re.Pattern]]] = []
        for pid, info in self.patterns.items():
            flags = re.MULTILINE if info.get("multiline") else 0
            compiled = []
            for sub in info["patterns"]:
                try:
                    compiled.append(re.compile(sub, flags))
                except re.error:
                    # Skip malformed rule entries rather than crashing the whole run.
                    continue
            self._compiled.append((pid, info, compiled))
        self._cache_key: Optional[tuple] = None
        self._prose_report = None
        self._chain_report = None

    def _load_patterns_from_rules(self, rules: Dict) -> Dict:
        patterns = {}
        for category in rules.get("categories", []):
            if not category.get("regex_patterns"):
                continue
            patterns[category["id"]] = {
                "name": category["name"],
                "patterns": category["regex_patterns"],
                "suggestion": "；".join(category["rewrite_principles"]),
                "severity": category["severity"],
                "weight": category.get("weight", 0.5),
                "count_threshold": category.get("count_threshold"),
                "multiline": category.get("multiline", False),
            }
        return patterns

    def _load_chapter_patterns(self, rules: Dict) -> Dict:
        patterns = {}
        for category in rules.get("chapter_categories", []):
            patterns[category["id"]] = {
                "name": category["name"],
                "patterns": category.get("regex_patterns", []),
                "suggestion": category.get("suggestion", ""),
                "severity": category.get("severity", "medium"),
            }
        return patterns

    def _match_suggestion(self, pattern_id: str, pattern_info: Dict, match) -> str:
        if pattern_id == "mixed_spacing" and match.lastindex and match.lastindex >= 2:
            return f"删除空格：{match.group(1)}{match.group(2)}"
        if pattern_id == "stat_symbol_spacing":
            return "删除统计符号两侧空格（如 M=3.263、p<0.05、N=120）"
        return pattern_info["suggestion"]

    @staticmethod
    def _match_context(line: str, match) -> str:
        start = max(0, match.start() - 20)
        end = min(len(line), match.end() + 20)
        return " ".join(line[start:end].split())

    def _ensure_stage_reports(self, text: str):
        if self._cache_key != (text,):
            self._prose_report = run_prose_analyzers(text)
            self._chain_report = run_semantic_chain_analyzers(text)
            self._cache_key = (text,)
        return self._prose_report, self._chain_report

    def detect_regex_matches(self, text: str) -> List[PatternMatch]:
        """Run only TOML regex categories (used by RuleBasedDetector)."""
        matches: List[PatternMatch] = []
        lines = text.split("\n")
        starts = _line_starts(text)
        for pid, pattern_info, compiled_list in self._compiled:
            count_threshold = pattern_info.get("count_threshold")
            is_multiline = bool(pattern_info.get("multiline"))
            for rx in compiled_list:
                if count_threshold is not None and len(rx.findall(text)) <= count_threshold:
                    continue
                if is_multiline:
                    for match in rx.finditer(text):
                        cs, ce = match.start(), match.end()
                        line_no = _line_no_of(starts, cs)
                        matches.append(
                            PatternMatch(
                                pattern_name=pattern_info["name"],
                                pattern_type=pid,
                                line_number=line_no,
                                content=match.group(0)[:50],
                                suggestion=self._match_suggestion(pid, pattern_info, match),
                                severity=pattern_info["severity"],
                                context=" ".join(text[max(0, cs - 20):ce + 20].split()),
                                char_start=cs,
                                char_end=ce,
                                weight=pattern_info["weight"],
                            )
                        )
                else:
                    offset = 0
                    for line_num, line in enumerate(lines, 1):
                        for match in rx.finditer(line):
                            cs, ce = offset + match.start(), offset + match.end()
                            matches.append(
                                PatternMatch(
                                    pattern_name=pattern_info["name"],
                                    pattern_type=pid,
                                    line_number=line_num,
                                    content=match.group(0)[:50],
                                    suggestion=self._match_suggestion(pid, pattern_info, match),
                                    severity=pattern_info["severity"],
                                    context=self._match_context(line, match),
                                    char_start=cs,
                                    char_end=ce,
                                    weight=pattern_info["weight"],
                                )
                            )
                        offset += len(line) + 1
        matches.sort(key=lambda m: (m.line_number, m.char_start, m.pattern_type))
        return matches

    def detect_patterns(self, text: str) -> List[PatternMatch]:
        """Regex + prose-structure + semantic-chain matches in one pass."""
        matches = self.detect_regex_matches(text)
        prose_report, chain_report = self._ensure_stage_reports(text)
        starts = _line_starts(text)

        for label, report in ((PROSE_ANALYZER_LABEL, prose_report), (CHAIN_ANALYZER_LABEL, chain_report)):
            for issue in report.issues:
                pos = _estimate_issue_offset(issue, text, starts)
                matches.append(
                    PatternMatch(
                        pattern_name=label,
                        pattern_type=issue.analyzer_id,
                        line_number=_line_no_of(starts, pos) if text else 1,
                        content=issue.evidence[:60],
                        suggestion=issue.suggestion,
                        severity=issue.severity,
                        context=issue.evidence[:100],
                        char_start=pos,
                        char_end=min(len(text), pos + len(issue.evidence)),
                        weight=ANALYZER_WEIGHT_OVERRIDES.get(issue.analyzer_id, 1.0),
                    )
                )
        return matches

    def calculate_metrics(self, text: str) -> DetectionMetrics:
        metrics = DetectionMetrics()
        parallel_count = sum(len(re.findall(p, text)) for p in self.parallel_patterns)
        metrics.parallel_structure_count = parallel_count

        total_chars = len(text.replace(" ", "").replace("\n", ""))
        connector_count = sum(len(re.findall(c, text)) for c in self.connector_words)
        if total_chars > 0:
            metrics.connector_density = round((connector_count / total_chars) * 100, 2)

        sentences = [s.strip() for s in re.split(r"[。！？；]", text) if s.strip()]
        if len(sentences) > 1:
            lengths = [len(s) for s in sentences]
            mean_length = sum(lengths) / len(lengths)
            variance = sum((x - mean_length) ** 2 for x in lengths) / len(lengths)
            metrics.sentence_length_std = round(math.sqrt(variance), 2)

        first_person_count = sum(len(re.findall(p, text)) for p in self.first_person_patterns)
        if sentences:
            metrics.first_person_ratio = round((first_person_count / len(sentences)) * 100, 2)
        return metrics

    def analyze_chapter_type(self, text: str) -> str:
        scores = {}
        for chapter_type, chapter_info in self.chapter_patterns.items():
            scores[chapter_type] = sum(len(re.findall(p, text)) for p in chapter_info["patterns"])
        if not scores or max(scores.values()) == 0:
            return "general"
        return str(max(scores.items(), key=lambda x: x[1])[0])

    def _calculate_ai_score(self, matches: List[PatternMatch], text_length: int) -> float:
        """启发式规则密度分（0-100，不是 AI 生成概率）。

        综合 severity（3/2/1）与 TOML 类别的 weight 后按每百字归一化。
        """
        if text_length <= 0 or not matches:
            return 0.0
        weighted_count = sum(
            _SEVERITY_WEIGHT.get(m.severity, 1) * max(0.0, float(getattr(m, "weight", 0.5)))
            for m in matches
        )
        score = min(100.0, (weighted_count / (text_length / 100.0)) * 10.0)
        return round(score, 1)

    def generate_report(self, text: str, matches: Optional[List[PatternMatch]] = None) -> Dict:
        if matches is None:
            matches = self.detect_patterns(text)
        prose_report, chain_report = self._ensure_stage_reports(text)

        severity_counts = Counter(m.severity for m in matches)
        type_counts = Counter(m.pattern_name for m in matches)
        chapter_type = self.analyze_chapter_type(text)
        chapter_names = {
            "general": "一般文本",
            "literature_review": "文献综述",
            "case_analysis": "案例分析",
            "strategy": "战略建议",
            "abstract": "摘要",
            "methodology": "方法论",
        }

        metrics = asdict(self.calculate_metrics(text))
        formatting_ids = getattr(self, "formatting_ids", set())
        expression_matches = [m for m in matches if m.pattern_type not in formatting_ids]
        formatting_matches = [m for m in matches if m.pattern_type in formatting_ids]
        # v2.5 calibrated scoring: ai_score counts expression/structure/evidence/rhythm
        # traces only; formatting (spaces etc.) is reported separately in format_score.
        ai_score = self._calculate_ai_score(expression_matches, len(text))
        format_score = self._calculate_ai_score(formatting_matches, len(text))
        ai_score_all_rules = self._calculate_ai_score(matches, len(text))

        # modify_plan covers BOTH regex matches and analyzer issues, so an empty
        # modify_plan truly means "no remaining issues detected".
        analyzer_entries = build_modify_plan(prose_report.issues + chain_report.issues)
        analyzer_line_map = {
            pid: next(
                (m.line_number for m in matches if m.pattern_type == pid and m.pattern_name in (PROSE_ANALYZER_LABEL, CHAIN_ANALYZER_LABEL)),
                1,
            )
            for pid in {e.analyzer_id for e in analyzer_entries}
        }
        for entry in analyzer_entries:
            entry.line_number = analyzer_line_map.get(entry.analyzer_id, 1)
            entry.count = sum(1 for m in matches if m.pattern_type == entry.analyzer_id)
        regex_entries = build_regex_modify_plan(matches, self.rules)
        combined = analyzer_entries + regex_entries
        combined.sort(key=lambda e: (_SEVERITY_RANK.get(e.severity, 3), e.line_number, e.analyzer_id))
        modify_plan = [e.to_dict() for e in combined]

        from scripts.analyzers.high_risk_annotator import build_annotations

        high_risk_annotations = [
            entry.to_dict()
            for entry in build_annotations(
                text=text,
                matches=matches,
                prose_issues=prose_report.issues,
                chain_issues=chain_report.issues,
                rules=self.rules,
            )
        ]

        cv_report_markdown = ""
        if prose_report.metrics.get("uniform_paragraphs") is not None:
            cv_report_markdown = render_cv_report(prose_report.metrics, include_footer=False)

        risk_level = (
            "high" if ai_score >= AI_SCORE_HIGH_THRESHOLD
            else "medium" if ai_score >= AI_SCORE_MEDIUM_THRESHOLD
            else "low"
        )
        starts = _line_starts(text)
        paragraph_risk = _build_paragraph_risk(text, expression_matches, set(self.patterns.keys()), starts)
        paragraph_risk_summary = {
            "total_paragraphs": len(paragraph_risk),
            "flagged_paragraphs": sum(1 for p in paragraph_risk if p["density_score"] > 0),
            "highest_score": max((p["density_score"] for p in paragraph_risk), default=0.0),
            "note": "本地非格式类规则密度定位（不含空格等格式类），不是知网等平台的按段判定；送检报告标红的段落请优先复核。",
        }
        return {
            "schema_version": SCHEMA_VERSION,
            "summary": {
                "total_issues": len(matches),
                "high_severity": severity_counts.get("high", 0),
                "medium_severity": severity_counts.get("medium", 0),
                "low_severity": severity_counts.get("low", 0),
                "detected_chapter": chapter_names.get(chapter_type, "一般文本"),
                "ai_score": ai_score,
                "format_score": format_score,
                "ai_score_all_rules": ai_score_all_rules,
                "expression_issue_count": len(expression_matches),
                "format_issue_count": len(formatting_matches),
                "risk_level": risk_level,
                "calibration_version": AI_SCORE_CALIBRATION_VERSION,
                "score_note": "ai_score 为非格式类（内容/语言/结构/证据/节奏）规则命中密度分（0-100），排版格式类单独计入 format_score；阈值 25/15 保持 v2.5 原值。v2.6 用 100 篇高质量人类 MBA 论文做阴性单侧调参（另有 21 篇原始参考集、42 篇锁定验证集：TNR 100%，Wilson 95% CI 91.62–100%），不是知网等系统的 AIGC 概率。",
            },
            "metrics": {
                **metrics,
                **prose_report.metrics,
                **chain_report.metrics,
            },
            "issue_types": dict(type_counts.most_common(10)),
            "matches": [asdict(m) for m in matches],
            "high_risk_annotations": high_risk_annotations,
            "modify_plan": modify_plan,
            "chapter_specific_advice": self._get_chapter_advice(chapter_type),
            "paragraph_risk": paragraph_risk,
            "paragraph_risk_summary": paragraph_risk_summary,
            "cv_report_data": bool(cv_report_markdown),
            "cv_report_markdown": cv_report_markdown,
        }

    def _get_chapter_advice(self, chapter_type: str) -> str:
        advice = {
            "literature_review": "本文本疑似文献综述章节。建议：1)按主题组织而非按作者罗列；2)进行比较分析而非简单陈述；3)明确指出研究空白。",
            "case_analysis": "本文本疑似案例分析章节。建议：1)精简背景信息，聚焦研究问题；2)提供具体数据和时间节点；3)分析因果机制。",
            "strategy": "本文本疑似战略建议章节。建议：1)确保建议具体可操作；2)考虑资源和能力约束；3)明确实施阶段和优先级。",
            "abstract": "本文本疑似摘要章节。建议：1)避免'本文针对...问题...提出了'等模板化表述；2)直接陈述研究内容和核心发现；3)控制字数，突出创新点。",
            "methodology": "本文本疑似方法论章节。建议：1)突出方法创新点而非流程描述；2)解释设计决策的原因；3)使用自然语言描述算法步骤。",
            "general": "请根据实际章节类型参考对应的改写建议。",
        }
        return advice.get(chapter_type, advice["general"])


def format_markdown_report(report: Dict) -> str:
    summary = report["summary"]
    metrics = report.get("metrics", {})
    md = f"""# AI 写作特征检测报告

> 说明：`ai_score` 是**非格式类** AI 表达痕迹的规则密度分（0–100），排版格式类（空格等）单独计入 `format_score`；二者都不是知网等检测系统的 AIGC 概率。v2.6 用 100 篇高质量人类 MBA 论文做阴性单侧权重校准，阈值保持 high≥25 / medium≥15；42 篇锁定验证集 TNR 100%（Wilson 95% CI 91.62–100%），21 篇原始参考集单独报告。

## 摘要

- **检测文本类型**: {summary["detected_chapter"]}
- **AI 表达痕迹分**: {summary["ai_score"]}/100（风险等级: {summary.get("risk_level", "low")}）
- **格式规范分**: {summary.get("format_score", "N/A")}/100（空格等格式类，与 AI 痕迹分开看）
- **全规则合计（旧口径对照）**: {summary.get("ai_score_all_rules", "N/A")}/100
- **发现问题总数**: {summary["total_issues"]}
  - 严重: {summary["high_severity"]}
  - 中等: {summary["medium_severity"]}
  - 轻微: {summary["low_severity"]}

## 关键统计指标

| 指标 | 数值 | 说明 |
|-----|------|------|
| 并列结构数量 | {metrics.get("parallel_structure_count", "N/A")} | 规整并列句式计数 |
| 逻辑连接词密度 | {metrics.get("connector_density", "N/A")}% | 每百字连接词数量 |
| 句长标准差 | {metrics.get("sentence_length_std", "N/A")} | 句式长度离散程度参考 |
| 段落级句长 CV | {metrics.get("sentence_cv", "N/A")} | 段落内句长变异系数均值 |

## 章节相关建议

{report["chapter_specific_advice"]}

## 问题类型分布

| 问题类型 | 出现次数 |
|---------|---------|
"""
    for issue_type, count in report["issue_types"].items():
        md += f"| {issue_type} | {count} |\n"

    md += """
## 详细问题列表（前 50 条）

| 行号 | 严重程度 | 问题类型 | 内容片段 | 修改建议 |
|-----|---------|---------|---------|---------|
"""
    for match in report["matches"][:50]:
        ctx = (match.get("context") or match["content"]).replace("|", "\\|").replace("\n", " ")
        suggestion = match["suggestion"].replace("|", "\\|").replace("\n", " ")
        md += f"| {match['line_number']} | {match['severity']} | {match['pattern_name']} | {ctx} | {suggestion} |\n"

    if len(report["matches"]) > 50:
        md += f"\n*还有 {len(report['matches']) - 50} 条未显示，完整列表见 JSON 报告的 matches 字段*\n"

    paragraph_risk = report.get("paragraph_risk") or []
    if paragraph_risk:
        top_paras = sorted(
            [p for p in paragraph_risk if p["density_score"] > 0],
            key=lambda p: (-p["density_score"], p["index"]),
        )[:10]
        md += (
            "\n## 段落级规则密度排行（Top 10）\n\n"
            "> 这是**本地规则命中密度的相对定位**，不是知网/维普的检测结果。"
            "媒体报道 2026-10-24 知网升级 V4.5 后检测更敏感、可能按段标红；"
            "若你的送检报告有标红段落，请优先复核标红段与本表高密度段。"
            "密度分 0–100 由本地正则命中加权后按字数归一；分层阈值 ≥30/≥15 仅为本地相对参考。\n\n"
        )
        if top_paras:
            md += "| 段落 | 行范围 | 密度分 | 命中 | 主要规则 | 段落预览 |\n|---:|---|---:|---:|---|---|\n"
            for p in top_paras:
                rules_txt = "、".join(f"{r['pattern_name']}×{r['count']}" for r in p["top_rules"]).replace("|", "\\|")
                preview = p["preview"].replace("|", "\\|")
                md += (
                    f"| {p['index']} | {p['line_start']}–{p['line_end']} | {p['density_score']} | "
                    f"{p['issue_count']} | {rules_txt} | {preview} |\n"
                )
        else:
            md += "所有段落的规则命中密度均为 0。\n"
        md += "\n"

    if report.get("high_risk_annotations"):
        md += "\n## 按句高风险聚合（供逐句改写）\n\n"
        for idx, item in enumerate(report["high_risk_annotations"][:30], 1):
            sentence = str(item.get("sentence", item.get("text", ""))).replace("\n", " ")
            md += f"{idx}. {sentence}\n"
        md += "\n"

    if report.get("fact_check"):
        fc = report["fact_check"]
        status = "✅ 通过" if fc.get("passed") else "❌ 未通过（存在锚点丢失/新增）"
        md += f"\n## 事实保真校验\n\n- 结果：{status}\n- 丢失数字/引用/编号：{len(fc.get('missing', []))} 处\n- 新增未在原稿出现的数字：{len(fc.get('added_numbers', []))} 处\n"
        for warning in fc.get("warnings", [])[:10]:
            md += f"- ⚠️ {warning}\n"

    if report.get("cv_report_markdown"):
        md += "\n" + report["cv_report_markdown"] + "\n"
    return md


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="AI 写作特征统一检测（规则 + 散文统计 + 语义链）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "示例:\n"
            "  python3 scripts/detect_ai_patterns.py input.txt -o report.json\n"
            "  python3 scripts/detect_ai_patterns.py input.txt -f markdown -o report.md\n"
        ),
    )
    parser.add_argument("input_file", help="输入文本文件路径")
    parser.add_argument("--output", "-o", help="输出报告文件路径")
    parser.add_argument("--format", "-f", choices=["json", "markdown"], default=None, help="输出格式（默认按扩展名判断，缺省 json）")
    parser.add_argument("--verbose", "-v", action="store_true", help="打印摘要信息")
    args = parser.parse_args(argv)

    try:
        text = Path(args.input_file).read_text(encoding="utf-8")
    except Exception as e:
        print(f"错误: 无法读取文件 {args.input_file} - {e}", file=sys.stderr)
        return 1

    detector = AIPatternDetector()
    report = detector.generate_report(text)

    fmt = args.format
    if fmt is None:
        fmt = "markdown" if (args.output and args.output.lower().endswith((".md", ".markdown"))) else "json"

    output = json.dumps(report, ensure_ascii=False, indent=2) if fmt == "json" else format_markdown_report(report)
    if args.output:
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output).write_text(output, encoding="utf-8")
        print(f"报告已保存至: {args.output}")
    else:
        # Keep stdout pure JSON when format is json.
        print(output)

    if args.verbose or (args.output and fmt == "markdown"):
        s = report["summary"]
        print(
            f"AI 表达痕迹分: {s['ai_score']}/100 ({s.get('risk_level')}) | 格式分: {s.get('format_score', 'N/A')} | "
            f"问题: {s['total_issues']} (严重 {s['high_severity']} / 中等 {s['medium_severity']} / 轻微 {s['low_severity']})",
            file=sys.stderr if fmt == "json" and not args.output else sys.stdout,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
