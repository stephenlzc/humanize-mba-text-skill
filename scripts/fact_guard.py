#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE

"""事实锚点保真门（Fact-Preservation Gate）。

在润色 / 改写前后做确定性比对，拦截以下高危问题：
1. 硬量化锚点丢失或被改数值：百分比、金额、年份、样本量 N=、带单位的数量、小数等；
2. 引用标号 ``[12]``、作者-年份引用 ``张三(2020)``、图表编号 ``图1-1`` 丢失；
3. 原文没有出现过的新增硬数字（防止模型编造数据）；
4. 关键否定结论被反转成肯定（如「未通过检验」被改成「通过检验」）。

裸小整数序号（如「三个方面」的「三/3」）与英文缩写的翻译只给软提示（warnings），不误伤正常润色。

命令行：
    python3 scripts/fact_guard.py --original old.txt --revised new.txt [--json out.json]
    python3 scripts/fact_guard.py --original old.txt --revised new.txt --strict  # 未通过时退出码为 1
"""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict, dataclass, field
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, Optional

_TOOL_VERSION = "2.0.0"


# 带硬语义的数字：小数、百分数、千分位数字、或普通整数。
# 注意 Python 3 的 \w 匹配汉字，所以前后边界必须用显式 ASCII 字符集。
_NUM_RE = re.compile(r"(?<![A-Za-z0-9_.])\d{1,3}(?:,\d{3})+(?:\.\d+)?|(?<![A-Za-z0-9_.])\d+(?:\.\d+)?")
_HARD_SUFFIX_RE = re.compile(
    r"^\s*(?:个百分点|%|％|基点|bps|万元|亿元|千元|百元|元|万|亿|倍|个月|小时|分钟|公里|千克|人次|人|次|天|个|台|件|份|家|项|篇|名|岁|kg|m)",
    re.IGNORECASE,
)
# 边界同样不能 \b（中文字符属于 \w），用前后非 ASCII 字母判断
_N_EQ_RE = re.compile(r"(?<![A-Za-z])[Nn]\s*=\s*(\d+(?:\.\d+)?)")
# 这些单位改变数值口径（如 20% vs 20、20万元 vs 20），必须保留在单位键里
_UNIT_SENSITIVE = {"%", "个百分点", "元", "万元", "亿元", "千元", "百元", "万", "亿", "倍", "基点", "bps"}
_CITATION_BRACKET_RE = re.compile(r"\[\s*\d+(?:\s*[-–—,，、]\s*\d+)*\s*\]")
# 作者-年份引用先定位括号年份，再向左提取紧邻的作者标识：
# 中文姓名取紧邻汉字串的最后 2 字（对前文语境不敏感，避免「张三」在句首提取为张三、
# 在「整理与张三」中提取成「理与张三」），英文取紧邻的字母姓氏。
_YEAR_PAREN_RE = re.compile(r"[（(]\s*((?:19|20)\d{2})\s*[）)]")
_ASCII_NAME_TAIL_RE = re.compile(r"([A-Za-z][A-Za-z.\-]*)\s*$")
_FIG_TABLE_RE = re.compile(r"[图表]\s*\d+(?:\s*[-–—.]\s*\d+)*")
_YEAR_RE = re.compile(r"^(?:19|20)\d{2}$")
_ACRONYM_RE = re.compile(r"\b[A-Z][A-Z0-9]{1,7}\b")
_ACRONYM_STOP = {
    "A", "I", "THE", "AND", "OR", "OF", "IN", "TO", "FOR", "ON", "IS", "IT", "AS", "BY", "AN", "NO",
}


def _canon_num(raw: str) -> str:
    cleaned = raw.replace(",", "").strip()
    try:
        d = Decimal(cleaned)
        return format(d.normalize(), "f")
    except InvalidOperation:
        return cleaned


@dataclass
class _AnchorBag:
    hard_numbers: Counter = field(default_factory=Counter)
    soft_numbers: Counter = field(default_factory=Counter)
    citations: Counter = field(default_factory=Counter)
    author_years: Counter = field(default_factory=Counter)
    fig_tables: Counter = field(default_factory=Counter)
    sample_sizes: Counter = field(default_factory=Counter)
    acronyms: Counter = field(default_factory=Counter)
    number_contexts: dict = field(default_factory=dict)


def _extract_author_years(text: str) -> tuple[Counter, list[tuple[int, int]]]:
    counts: Counter = Counter()
    spans: list[tuple[int, int]] = []
    for m in _YEAR_PAREN_RE.finditer(text):
        pos = m.start()
        while pos > 0 and text[pos - 1] in " \t":
            pos -= 1
        etal = False
        # Optional "等" or "et al." between name and year
        if pos > 0 and text[pos - 1] == "等":
            etal = True
            pos -= 1
            while pos > 0 and text[pos - 1] in " \t":
                pos -= 1
        else:
            et_al_m = re.search(r"\bet\s+al\.?$", text[max(0, pos - 15):pos])
            if et_al_m:
                etal = True
                pos = max(0, pos - 15) + et_al_m.start()
                while pos > 0 and text[pos - 1] in " \t":
                    pos -= 1

        j = pos
        while j > 0 and "\u4e00" <= text[j - 1] <= "\u9fff":
            j -= 1
        cjk_run = text[j:pos]
        if len(cjk_run) >= 2:
            name_key = cjk_run[-2:]
            start = pos - 2
        elif len(cjk_run) == 1:
            name_key = cjk_run
            start = j
        else:
            prefix = text[max(0, pos - 30):pos]
            am = _ASCII_NAME_TAIL_RE.search(prefix)
            if not am:
                continue
            name_key = am.group(1)
            start = max(0, pos - 30) + am.start(1)
        key = f"{name_key}{'等' if etal else ''}({m.group(1)})"
        counts[key] += 1
        spans.append((start, m.end()))
    return counts, spans


def _extract_bag(text: str) -> _AnchorBag:
    bag = _AnchorBag()

    ay_counts, ay_spans = _extract_author_years(text)
    bag.author_years = ay_counts

    # 引用标号、图表编号、作者-年份引用已单独建桶，其内部数字不重复计入普通数字桶。
    # N=120 保留 sample_sizes 记录且其数值保留在普通数字桶，方便改写成「120份问卷」仍能对应。
    excluded_spans: list[tuple[int, int]] = list(ay_spans)
    for rx in (_CITATION_BRACKET_RE, _FIG_TABLE_RE):
        excluded_spans.extend(m.span() for m in rx.finditer(text))

    def _is_excluded(pos: int) -> bool:
        return any(s <= pos < e for s, e in excluded_spans)

    for m in _NUM_RE.finditer(text):
        if _is_excluded(m.start()):
            continue
        raw = m.group(0)
        suffix_window = text[m.end():m.end() + 16]
        suffix_match = _HARD_SUFFIX_RE.match(suffix_window)
        unit = suffix_match.group(0).strip() if suffix_match else ""
        norm_unit = "%" if unit == "％" else unit.lower() if unit.isascii() else unit
        value = _canon_num(raw)
        key = f"{value}{norm_unit}" if norm_unit in _UNIT_SENSITIVE else value
        int_val = int(Decimal(value)) if value.replace(".", "", 1).isdigit() else 0
        is_small_count = int_val < 10 and "." not in raw and norm_unit in ("", "个", "项")
        if is_small_count:
            bag.soft_numbers[key] += 1
        else:
            bag.hard_numbers[key] += 1
            bag.number_contexts.setdefault(
                key, " ".join(text[max(0, m.start() - 12):m.end() + 12].split())
            )

    for m in _CITATION_BRACKET_RE.finditer(text):
        bag.citations[re.sub(r"\s+", "", m.group(0)).replace("，", ",").replace("、", ",")] += 1
    for m in _FIG_TABLE_RE.finditer(text):
        norm = re.sub(r"\s+", "", m.group(0))
        norm = re.sub(r"[-–—.]", "-", norm)
        bag.fig_tables[norm] += 1
    for m in _N_EQ_RE.finditer(text):
        bag.sample_sizes[f"N={_canon_num(m.group(1))}"] += 1
    for m in _ACRONYM_RE.finditer(text):
        tok = m.group(0)
        if tok not in _ACRONYM_STOP and not tok.isdigit():
            bag.acronyms[tok] += 1
    return bag


# (label, negated_pattern, affirmative_pattern_in_revised_only)
_POLARITY_RULES = [
    ("「未通过」被改成肯定通过", r"(?:未通过|没有通过|未获通过)", r"(?<!未)(?<!不)通过(?:了)?(?:检验|测试|考核|显著性)"),
    ("「不显著/未显著」被改成显著结论", r"(?:不显著|未显著|不具显著性|未达到显著|未达显著)", r"(?:显著为正|显著为负|显著正向影响|显著负向影响|具有显著影响|显著(?:提升|提高|增加|降低|减少|改善|促进|抑制)了?)"),
    ("「负相关」被改成正相关", r"(?:负相关|反向相关|负向影响)", r"(?:正相关|正向相关|显著正相关)"),
    ("「不支持假设」被改成支持假设", r"(?:不支持[^，。]{0,6}假设|假设[^，。]{0,4}未(?:得到)?支持)", r"(?:支持[^，。]{0,4}假设|假设(?:得到|得到了)?支持|验证了[^，。]{0,4}假设|假设成立)"),
]


@dataclass
class FactCheckReport:
    passed: bool
    missing: list[dict]
    added_numbers: list[dict]
    polarity_alerts: list[str]
    warnings: list[str]
    anchor_stats: dict

    def to_dict(self) -> dict:
        return asdict(self)

    def summary_text(self) -> str:
        status = "PASS" if self.passed else "FAIL"
        return (
            f"{status} | 硬锚点保留率 {self.anchor_stats['preservation_rate']:.1%} "
            f"({self.anchor_stats['preserved_hard']}/{self.anchor_stats['original_hard_total']}) "
            f"| 丢失 {len(self.missing)} 类 | 新增数字 {len(self.added_numbers)} 类 | 极性警报 {len(self.polarity_alerts)} 条"
        )


def compare_anchors(original: str, revised: str) -> FactCheckReport:
    """Compare fact anchors between ``original`` and ``revised`` text."""
    orig = _extract_bag(original)
    rev = _extract_bag(revised)

    missing: list[dict] = []
    preserved = 0
    original_hard_total = 0

    buckets = [
        ("number", "数字/指标", orig.hard_numbers, rev.hard_numbers),
        ("citation", "文献引用标号", orig.citations, rev.citations),
        ("author_year", "作者-年份引用", orig.author_years, rev.author_years),
        ("figure_table", "图表编号", orig.fig_tables, rev.fig_tables),
    ]
    for kind, label, o_cnt, r_cnt in buckets:
        for key, o_n in sorted(o_cnt.items()):
            original_hard_total += o_n
            r_n = r_cnt.get(key, 0)
            preserved += min(o_n, r_n)
            if r_n < o_n:
                item = {
                    "kind": kind,
                    "label": label,
                    "value": key,
                    "original_count": o_n,
                    "revised_count": r_n,
                }
                if kind == "number" and key in orig.number_contexts:
                    item["context"] = orig.number_contexts[key]
                missing.append(item)

    added_numbers: list[dict] = []
    for key, r_n in sorted(rev.hard_numbers.items()):
        o_n = orig.hard_numbers.get(key, 0)
        if r_n > o_n and o_n == 0:
            # Find context in revised for debugging
            pure = re.match(r"^([\d.]+)", key).group(1)
            m = re.search(r"(?<![\w.])" + re.escape(pure) + r"(?![\d.])", revised)
            ctx = " ".join(revised[max(0, m.start() - 12):m.end() + 12].split()) if m else ""
            added_numbers.append({"value": key, "revised_count": r_n, "context": ctx})

    polarity_alerts: list[str] = []
    for label, neg_re, pos_re in _POLARITY_RULES:
        # Remove negated spans first so phrases like 「未显著降低」 do not self-match
        # the inner 「显著降低」 when checking pre-existing affirmative claims.
        orig_without_neg = re.sub(neg_re, "", original)
        if re.search(neg_re, original) and re.search(pos_re, revised) and not re.search(pos_re, orig_without_neg):
            polarity_alerts.append(f"疑似极性反转（{label}），请人工核对原文结论方向。")

    warnings: list[str] = []
    # Soft polarity disappearance (rephrasing can legitimately change wording)
    for phrase in ("不显著", "负相关", "未通过", "不能", "不宜"):
        if original.count(phrase) > 0 and revised.count(phrase) == 0:
            warnings.append(f"原文中的「{phrase}」（{original.count(phrase)} 处）在改后未出现，请确认否定含义仍被保留。")
    # Acronym changes (could be translation into Chinese, or real loss)
    for tok, o_n in sorted(orig.acronyms.items()):
        if rev.acronyms.get(tok, 0) < o_n:
            warnings.append(f"英文缩写/模型名「{tok}」出现次数减少（{o_n} → {rev.acronyms.get(tok, 0)}），如非有意改为中文全称请恢复。")
    # Bare small-integer changes (informational only)
    soft_changed = [
        f"{k}({o_n}→{rev.soft_numbers.get(k, 0)})"
        for k, o_n in orig.soft_numbers.items()
        if rev.soft_numbers.get(k, 0) != o_n
    ]
    if soft_changed:
        warnings.append("普通小数字/序数变化（如列举项数量），请顺带确认：" + "、".join(soft_changed[:10]))

    passed = not missing and not added_numbers and not polarity_alerts
    preservation_rate = (preserved / original_hard_total) if original_hard_total else 1.0
    return FactCheckReport(
        passed=passed,
        missing=missing,
        added_numbers=added_numbers,
        polarity_alerts=polarity_alerts,
        warnings=warnings,
        anchor_stats={
            "original_hard_total": original_hard_total,
            "preserved_hard": preserved,
            "preservation_rate": round(preservation_rate, 4),
            "original_chars": len(original),
            "revised_chars": len(revised),
        },
    )


def render_fact_check_markdown(report: FactCheckReport | dict) -> str:
    d = report.to_dict() if isinstance(report, FactCheckReport) else report
    status = "✅ 通过" if d["passed"] else "❌ 未通过"
    lines = [
        "## 事实锚点保真校验",
        "",
        f"- 结论：{status}（硬锚点保留率 {d['anchor_stats']['preservation_rate']:.1%}，"
        f"{d['anchor_stats']['preserved_hard']}/{d['anchor_stats']['original_hard_total']}）",
        "",
    ]
    if d["missing"]:
        lines += ["### ❌ 丢失或被改数值的硬锚点", "", "| 类型 | 原锚点 | 原次数 | 改后次数 |", "|---|---|---|---|"]
        for m in d["missing"]:
            lines.append(f"| {m['label']} | `{m['value']}` | {m['original_count']} | {m['revised_count']} |")
        lines.append("")
    if d["added_numbers"]:
        lines += ["### ❌ 原稿未出现的新增硬数字（疑似编造）", "", "| 新增数字 | 出现次数 | 上下文 |", "|---|---|---|"]
        for a in d["added_numbers"]:
            ctx = a.get("context", "").replace("|", "\\|")
            lines.append(f"| `{a['value']}` | {a['revised_count']} | {ctx} |")
        lines.append("")
    if d["polarity_alerts"]:
        lines += ["### ❌ 结论极性警报", ""] + [f"- {w}" for w in d["polarity_alerts"]] + [""]
    if d["warnings"]:
        lines += ["### ⚠️ 需人工确认的软提示", ""] + [f"- {w}" for w in d["warnings"]] + [""]
    return "\n".join(lines)


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="事实锚点保真校验：比对改写前后的数字、引用、编号与结论方向")
    parser.add_argument("--original", "-o", required=True, help="改写前原文文件")
    parser.add_argument("--revised", "-r", required=True, help="改写后文本文件")
    parser.add_argument("--json", dest="json_path", help="把校验结果另存为 JSON")
    parser.add_argument("--markdown", dest="md_path", help="把校验结果另存为 Markdown 报告")
    parser.add_argument("--strict", action="store_true", help="未通过时返回退出码 1（适合 CI / 自动流水线拦截）")
    args = parser.parse_args(argv)

    original = Path(args.original).read_text(encoding="utf-8")
    revised = Path(args.revised).read_text(encoding="utf-8")
    rep = compare_anchors(original, revised)

    print(rep.summary_text())
    md = render_fact_check_markdown(rep)
    if args.json_path:
        Path(args.json_path).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json_path).write_text(json.dumps(rep.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_path:
        Path(args.md_path).parent.mkdir(parents=True, exist_ok=True)
        Path(args.md_path).write_text(md, encoding="utf-8")
    if not rep.passed:
        print(md)
    return 1 if (args.strict and not rep.passed) else 0


if __name__ == "__main__":
    sys.exit(main())
