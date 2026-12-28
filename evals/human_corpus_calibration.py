#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE

"""人类语料校准：用高质量人工撰写的 MBA 论文校准 AI 表达痕迹分的阈值。

语料：`human-writing-paper/.extracted/*.txt`（本地 31 篇学位论文的 PDF 提取文本）。
这些论文只用于本地校准，不随仓库提交；本脚本只把聚合指标和文件名/分数写入
JSON，不写入任何正文片段。

流程：
1. 通用清洗：去掉封面后的目录区、重复页眉、独立页码、参考文献，合并 PDF 断行；
   同时生成「纯散文」子集（去掉标题、图注、数字占优的表格/数据块）。
2. 质量筛选：只把提取质量合格的 PDF 当作「人类模板」：
   - weird_ratio <= 0.005（原始提取文本中异常字符占比；乱码/OCR 损坏的排除）
   - cjk_space_per1000 <= 30（清洗后正文里汉字与汉字之间夹空格的比例）
   - 25000 <= body_chars <= 120000（排除明显残缺或重复抽取的文本）
3. 用统一检测器分别计算每篇论文清洗后正文的：
   - ai_score：当前权重口径（v2.6 起为阴性校准权重；非格式类表达/结构/语义链规则密度分）
   - ai_score_all_rules：旧口径（包含格式类，用于对比旧方法的真阴性率）
4. 统计新口径下人类论文被判为「非高风险」的真阴性率与 Wilson 95% 置信区间，
   并对比旧口径（全规则分 >= 70 视为高风险阳性）。

运行：
    python3 evals/human_corpus_calibration.py [--corpus DIR] [--json-out FILE] [--write-clean-dir DIR]
"""

from __future__ import annotations

import argparse
from collections import Counter
import json
import math
from pathlib import Path
import re
import statistics as st
import sys
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.detect_ai_patterns import (  # noqa: E402
    AI_SCORE_HIGH_THRESHOLD,
    AI_SCORE_MEDIUM_THRESHOLD,
    AIPatternDetector,
    SCHEMA_VERSION,
)

DEFAULT_CORPUS = ROOT / "human-writing-paper" / ".extracted"
DEFAULT_OUT = Path(__file__).resolve().with_name("human_corpus_calibration.json")
DEFAULT_CASES = Path(__file__).resolve().with_name("cases.json")
TOOL_VERSION = "2.6.0"

# 质量筛选标准（在 README / docs 中同步说明）。
QUALITY_FILTER = {
    "weird_ratio_max": 0.005,
    "cjk_space_per1000_max": 30.0,
    "body_chars_min": 25000,
    "body_chars_max": 120000,
}

# 旧口径：全规则分（含格式类）>= 70 视为 high。
LEGACY_HIGH_THRESHOLD = 70.0

WILSON_Z = 1.96

# 与正文清洗无关、但出现在论文里的常规标点/符号白名单。
_ALLOWED_EXTRA = set(
    "，。、；：！？（）《》“”‘’—…·【】〈〉「」『』～%％,.;:!?()[]{}<>+-=*/\\\"'|_&@#$^`~"
)


def _norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def _is_chapter_heading(line: str) -> bool:
    s = line.strip()
    if len(s) > 40 or "..." in s or "…" in s:
        return False
    if re.match(r"^第\s*[1一]\s*章", s):
        return True
    if re.match(r"^[1一]\s*[、.．]?\s*(绪\s*论|前\s*言|引\s*言|导\s*论)", s):
        return True
    return False


def _is_heading(s: str) -> bool:
    s = s.strip()
    if len(s) >= 120:
        return False
    return bool(
        re.match(
            r"^(第[一二三四五六七八九十]+章|[0-9]+(\.[0-9]+)+\s?|[0-9]+(\.[0-9]+)+[\u4e00-\u9fff]"
            r"|中文摘要|摘\s*要|Abstract$|ABSTRACT$|RESEARCH ON|关键词|关键字|Key\s*words)",
            s,
        )
    )


def _is_caption_or_data(s: str) -> bool:
    s = s.strip()
    nonspace = re.sub(r"\s", "", s)
    if len(nonspace) < 15:
        return True
    digits = sum(c.isdigit() for c in nonspace)
    cjk = sum("\u4e00" <= c <= "\u9fff" for c in nonspace)
    if digits / len(nonspace) > 0.15 and cjk < len(nonspace) * 0.5:
        return True
    if re.match(r"^[图表]\s*\d", s) or s.startswith("资料来源") or s.startswith("数据来源"):
        return True
    if s.startswith("单位：") or s.startswith("单位:"):
        return True
    return False


def _is_page_number(s: str) -> bool:
    s = s.strip()
    return bool(
        re.fullmatch(r"[0-9]{1,4}", s)
        or re.fullmatch(r"[ivxlcdm]{1,8}", s)
        or re.fullmatch(r"[IVXLCDM]{1,8}", s)
    )


def _is_dot_leader(s: str) -> bool:
    return bool(re.search(r"\.{4,}|…{2,}|\.{2,}\s*[0-9IVXLivxl]+\s*$", s))


def _join_block(lines: List[str]) -> str:
    out = ""
    for ln in lines:
        s = ln.strip()
        if not s:
            continue
        if not out:
            out = s
            continue
        prev, nxt = out[-1], s[0]
        ascii_prev = prev.isascii() and (prev.isalnum() or prev in ".,;:!?)]}%")
        ascii_next = nxt.isascii() and (nxt.isalnum() or nxt in "([{%$")
        out += (" " if (ascii_prev and ascii_next) else "") + s
    return re.sub(r"[ \t]{2,}", " ", out).strip()


def clean_thesis_text(raw: str) -> Tuple[str, str, Dict]:
    """清洗论文提取文本，返回 (body, prose, boundaries)。

    body: 中文/英文摘要 + 正文章节（含标题、图注、表格块等，供整体检测）。
    prose: 进一步剔除标题、图注与数字占优数据块后的纯散文（供复核）。
    """
    raw = raw.replace("\r\n", "\n").replace("\r", "\n").replace("\f", "\n\n")
    lines = raw.split("\n")
    n = len(lines)

    def find(pred, start: int = 0, end: int | None = None) -> int:
        end = n if end is None else end
        for i in range(start, end):
            if pred(lines[i]):
                return i
        return -1

    toc = find(lambda l: re.fullmatch(r"\s*目\s*录\s*", l))
    abs_idx = find(
        lambda l: re.fullmatch(r"\s*(中文)?摘\s*要\s*", l), 0, toc if toc >= 0 else n
    )
    after = (toc + 1) if toc >= 0 else (abs_idx + 1 if abs_idx >= 0 else 0)
    ch1 = find(_is_chapter_heading, after)
    search_from = max(ch1, after, 0)
    ref = find(lambda l: re.fullmatch(r"\s*参\s*考\s*文\s*献\s*", l), search_from)
    if ref < 0:
        ref = find(lambda l: re.match(r"^参\s*考\s*文\s*献\s*$", l.strip()), search_from)
    end = ref if ref >= 0 else n
    start = abs_idx if abs_idx >= 0 else (ch1 if ch1 >= 0 else after)
    toc_range = range(toc, ch1) if (toc >= 0 and ch1 > toc) else range(0, 0)

    cand = [(i, lines[i]) for i in range(start, end) if i not in toc_range]
    cand = [
        (i, l)
        for i, l in cand
        if not _is_dot_leader(l) and not _is_page_number(l)
    ]
    # Remove repeated short running headers/footers (normalized whitespace).
    norm_counts = Counter(_norm_ws(l) for _, l in cand if l.strip())

    def is_header(line: str) -> bool:
        s = _norm_ws(line)
        return (
            len(s) < 120
            and "。" not in s
            and "，" not in s
            and norm_counts[s] >= 5
        )

    cand = [(i, l) for i, l in cand if not l.strip() or not is_header(l)]

    blocks: List[List[str]] = []
    cur: List[str] = []
    for _, line in cand:
        if line.strip():
            cur.append(line.rstrip())
        elif cur:
            blocks.append(cur)
            cur = []
    if cur:
        blocks.append(cur)

    body_paras = [p for p in (_join_block(b) for b in blocks) if p]
    body = "\n\n".join(body_paras)
    prose_paras = [
        p for p in body_paras if not _is_heading(p) and not _is_caption_or_data(p)
    ]
    prose = "\n\n".join(prose_paras)
    boundaries = {
        "toc_line": toc,
        "abstract_line": abs_idx,
        "chapter1_line": ch1,
        "references_line": ref,
        "start_line": start,
        "end_line": end,
    }
    return body, prose, boundaries


def extraction_quality(raw: str, body: str) -> Dict:
    """PDF 提取质量指标（用于筛选高质量人类模板）。"""
    nonspace = re.sub(r"\s", "", raw)
    cjk = sum("\u4e00" <= c <= "\u9fff" for c in nonspace)
    weird = sum(
        1
        for c in nonspace
        if not ("\u4e00" <= c <= "\u9fff")
        and not c.isalnum()
        and c not in _ALLOWED_EXTRA
    )
    body_cjk = sum("\u4e00" <= c <= "\u9fff" for c in body)
    cjk_space = len(re.findall(r"[\u4e00-\u9fff]\s+[\u4e00-\u9fff]", body))
    return {
        "raw_chars": len(raw),
        "cjk_ratio": round(cjk / max(len(nonspace), 1), 2),
        "weird_ratio": round(weird / max(len(nonspace), 1), 4),
        "cjk_space_per1000": round(cjk_space / max(body_cjk, 1) * 1000, 1),
        "body_chars": len(body),
    }


def wilson_interval(successes: int, n: int, z: float = WILSON_Z) -> Dict:
    """Wilson score 95% CI for a binomial proportion (returns fractions and %)."""
    if n <= 0:
        return {"lower": 0.0, "upper": 0.0, "lower_pct": 0.0, "upper_pct": 0.0}
    p = successes / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    lower = max(0.0, center - margin)
    upper = min(1.0, center + margin)
    return {
        "successes": successes,
        "n": n,
        "lower": round(lower, 4),
        "upper": round(upper, 4),
        "lower_pct": round(lower * 100, 2),
        "upper_pct": round(upper * 100, 2),
        "z": z,
    }


def _score_stats(values: List[float]) -> Dict:
    if not values:
        return {"n": 0}
    return {
        "n": len(values),
        "min": min(values),
        "max": max(values),
        "mean": round(st.mean(values), 2),
        "median": round(st.median(values), 2),
        "sd": round(st.stdev(values), 2) if len(values) > 1 else 0.0,
    }


def calibrate(corpus_dir: Path, cases_path: Path | None = None) -> Dict:
    """Run the full calibration and return the aggregate JSON-able payload."""
    files = sorted(corpus_dir.glob("*.txt"))
    if not files:
        raise FileNotFoundError(
            f"未找到语料文本：{corpus_dir}（需要 local human-writing-paper/.extracted/*.txt）"
        )
    detector = AIPatternDetector()
    rows: List[Dict] = []
    for path in files:
        raw = path.read_text(encoding="utf-8", errors="replace")
        body, prose, boundaries = clean_thesis_text(raw)
        quality = extraction_quality(raw, body)
        body_report = detector.generate_report(body)
        body_summary = body_report["summary"]
        prose_summary = detector.generate_report(prose)["summary"]
        reasons = []
        if quality["weird_ratio"] > QUALITY_FILTER["weird_ratio_max"]:
            reasons.append("weird_ratio")
        if quality["cjk_space_per1000"] > QUALITY_FILTER["cjk_space_per1000_max"]:
            reasons.append("cjk_space_per1000")
        if quality["body_chars"] < QUALITY_FILTER["body_chars_min"]:
            reasons.append("body_too_short")
        if quality["body_chars"] > QUALITY_FILTER["body_chars_max"]:
            reasons.append("body_too_long")
        rows.append(
            {
                "file": path.stem,
                "included": not reasons,
                "exclusion_reasons": reasons,
                "body_chars": quality["body_chars"],
                "prose_chars": len(prose),
                "weird_ratio": quality["weird_ratio"],
                "cjk_space_per1000": quality["cjk_space_per1000"],
                "cjk_ratio": quality["cjk_ratio"],
                "raw_chars": quality["raw_chars"],
                "ai_score": body_summary["ai_score"],
                "ai_score_all_rules": body_summary["ai_score_all_rules"],
                "format_score": body_summary["format_score"],
                "prose_ai_score": prose_summary["ai_score"],
                "prose_ai_score_all_rules": prose_summary["ai_score_all_rules"],
                "boundaries": boundaries,
            }
        )

    included = [r for r in rows if r["included"]]
    scores = sorted(r["ai_score"] for r in included)
    legacy_scores = sorted(r["ai_score_all_rules"] for r in included)
    tn = sum(1 for s in scores if s < AI_SCORE_HIGH_THRESHOLD)
    legacy_tn = sum(1 for s in legacy_scores if s < LEGACY_HIGH_THRESHOLD)
    n = len(included)
    tnr = round(tn / n, 4) if n else 0.0
    legacy_tnr = round(legacy_tn / n, 4) if n else 0.0
    wilson = wilson_interval(tn, n)
    legacy_wilson = wilson_interval(legacy_tn, n)

    result: Dict = {
        "schema_version": "1.0",
        "tool_version": TOOL_VERSION,
        "detector_schema_version": SCHEMA_VERSION,
        "corpus": {
            "dir": "human-writing-paper/.extracted",
            "n_texts": len(rows),
            "note": "本地私有语料仅用于校准；本 JSON 只含文件名/分数/聚合指标，不含正文。",
        },
        "quality_filter": QUALITY_FILTER,
        "score_definition": {
            "ai_score": "非格式类（表达/语言/结构/证据/节奏/语义链）规则命中密度分，0-100",
            "format_score": "排版格式类（空格等）规则密度分，单列，不计入 ai_score",
            "ai_score_all_rules": "旧口径：全部规则（含格式类）的密度分，用于对比旧方法",
            "thresholds": {
                "high": AI_SCORE_HIGH_THRESHOLD,
                "medium": AI_SCORE_MEDIUM_THRESHOLD,
            },
            "threshold_calibration": (
                f"medium={AI_SCORE_MEDIUM_THRESHOLD} 取在人类最高分之上；"
                f"high={AI_SCORE_HIGH_THRESHOLD} 与 AI 模板样本最低分保持间隔。"
            ),
        },
        "results": {
            "n_total": len(rows),
            "n_high_quality": n,
            "n_excluded": len(rows) - n,
            "human_scores": scores,
            "human_score_stats": _score_stats(scores),
            "human_prose_scores": sorted(r["prose_ai_score"] for r in included),
            "true_negative_count": tn,
            "true_negative_rate": tnr,
            "wilson_95ci": wilson,
            "meets_target": bool(tnr >= 0.80 and wilson["lower"] >= 0.80),
            "legacy_all_rules": {
                "high_threshold": LEGACY_HIGH_THRESHOLD,
                "human_scores": legacy_scores,
                "false_positive_count": n - legacy_tn,
                "true_negative_count": legacy_tn,
                "true_negative_rate": legacy_tnr,
                "wilson_95ci": legacy_wilson,
            },
        },
        "rows": rows,
        "limitations": [
            "校准集同时也是评估集（无独立 holdout），n=21，结果只说明阈值在这批人类语料上的表现，不等于对其他学科/写作风格/年份的泛化保证。",
            "人类标签来自公开 MBA 学位论文（2020 年前后为主），不含任何 AI 生成文本；AI 侧只用公开评测集的模板样本与合成段落做分离度参考。",
            "ai_score 是本地规则启发式分数，不是知网/维普等平台的 AIGC 概率；语义层评审（semantic_review）另算子项，也不参与本阈值校准。",
            "低质量 OCR/排版污染的 10 篇论文按透明标准排除，未作为阴性样本学习。",
        ],
    }

    if cases_path and cases_path.exists():
        cases = json.loads(cases_path.read_text(encoding="utf-8"))
        result["evaluation_samples"] = {
            "natural_scores": [
                detector.generate_report(t)["summary"]["ai_score"]
                for t in cases.get("natural_samples", [])
            ],
            "template_scores": [
                detector.generate_report(t)["summary"]["ai_score"]
                for t in cases.get("template_samples", [])
            ],
            "note": "公开 evals/cases.json 的自然段/模板段（合成样本），仅作阈值分离度参考，不参与人类 TNR 计算。",
        }
    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="人类语料校准：计算校准阈值下的真阴性率与 95% CI")
    parser.add_argument("--corpus", default=str(DEFAULT_CORPUS), help="提取文本目录（*.txt）")
    parser.add_argument("--json-out", default=str(DEFAULT_OUT), help="输出校准 JSON 路径")
    parser.add_argument("--cases", default=str(DEFAULT_CASES), help="公开评测样本 cases.json")
    parser.add_argument(
        "--write-clean-dir",
        default=None,
        help="可选：把清洗后的 body/prose 写到该目录（默认不写；不要提交到仓库）",
    )
    args = parser.parse_args(argv)

    corpus_dir = Path(args.corpus)
    if not corpus_dir.is_absolute():
        corpus_dir = (ROOT / corpus_dir).resolve()
    try:
        result = calibrate(corpus_dir, Path(args.cases))
    except FileNotFoundError as e:
        print(f"错误: {e}", file=sys.stderr)
        return 2

    out = Path(args.json_out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if args.write_clean_dir:
        clean_dir = Path(args.write_clean_dir)
        clean_dir.mkdir(parents=True, exist_ok=True)
        for path in sorted(corpus_dir.glob("*.txt")):
            raw = path.read_text(encoding="utf-8", errors="replace")
            body, prose, _ = clean_thesis_text(raw)
            (clean_dir / f"{path.stem}.body.txt").write_text(body, encoding="utf-8")
            (clean_dir / f"{path.stem}.prose.txt").write_text(prose, encoding="utf-8")

    r = result["results"]
    print(f"人类论文：{r['n_high_quality']}/{r['n_total']} 篇通过高质量筛选")
    print(
        f"新口径 ai_score < {AI_SCORE_HIGH_THRESHOLD}："
        f"{r['true_negative_count']}/{r['n_high_quality']} = {r['true_negative_rate'] * 100:.1f}%"
        f"（Wilson 95% CI {r['wilson_95ci']['lower_pct']:.1f}%–{r['wilson_95ci']['upper_pct']:.1f}%）"
    )
    legacy = r["legacy_all_rules"]
    print(
        f"旧口径（全规则 >= {legacy['high_threshold']} 视为高风险）："
        f"TNR {legacy['true_negative_rate'] * 100:.1f}%，"
        f"假阳性 {legacy['false_positive_count']} 篇"
    )
    print(f"校准 JSON 已保存：{out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
