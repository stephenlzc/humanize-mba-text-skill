#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""语义评审（LLM）层：在确定性规则检测之后，由大模型读取关键段落做语义判断。

分工：
- 规则引擎（detect_ai_patterns.py）负责「哪里有模板词/结构规律/跨段模式」；
- 语义评审层负责「这句话到底空不空泛、有没有因果、证据够不够、像不像作者本人说的」；
- 默认由宿主 Agent（Claude Code / Codex / DSH 等）按评审包中的 rubric 填写评分；
  也可通过 `call` 子命令调用任何 OpenAI 兼容 Chat Completions API（需自己提供 key）。

子命令：
    prepare  --report report.json --text input.txt --out pack.json [--result-template result.json] [--top 12]
    apply    --report report.json --review result.json --out report_with_semantic.json [--out-md final.md]
    call     --pack pack.json --out result.json --model MODEL [--base-url URL] [--api-key-env LLM_API_KEY]

隐私提醒：review 包包含正文段落；调用外部 API 前请确认内容可外发（涉密/企业未公开数据先脱敏）。
"""

from __future__ import annotations

import argparse
from datetime import datetime
import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional
import urllib.error
import urllib.request

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))


SEMANTIC_SCHEMA_VERSION = "1.0"
SEMANTIC_KEYS = ("template_tone", "specificity", "evidence_support", "logical_flow", "author_voice")
VERDICTS = ("keep", "polish", "rewrite")

RUBRIC = {
    "template_tone": "模板腔 / AI 陈词滥调程度（1=自然有现场感，5=高度模板化，满篇套话）",
    "specificity": "具体程度（1=空泛抽象，5=有具体对象、场景、数字、动作）",
    "evidence_support": "证据支撑（1=没有依据或空口判断，5=有可核查的数据/来源/机制）",
    "logical_flow": "推理与因果（1=跳跃或只下结论，5=前提—推理—结论链清晰）",
    "author_voice": "作者立场（1=看不出作者自己的判断，5=有清楚、克制的作者判断与边界）",
}

INSTRUCTIONS = (
    "你是中文学术论文的语义表达评审。请只根据给定段落的文字，按下列 5 个维度各打 1–5 整数分，"
    "并给出 verdict（keep=自然具体无需改；polish=局部模板腔可小改；rewrite=明显空泛/模板化建议重写）"
    "和简短中文理由。不要判断作者身份，不要编造数据、文献或访谈；不要因为文字规范通顺就判为 AI。"
    "如果段落引用数据或理论，请按是否给出了来源/机制判断 evidence_support，而不是按词形判断。"
)


def _load_format_ids() -> set[str]:
    from scripts.rule_loader import load_rules

    return {c["id"] for c in load_rules(include_groups=["formatting"])["categories"]}


def _severity_weight(sev: str) -> int:
    return {"high": 3, "medium": 2, "low": 1}.get(sev, 1)


def select_review_units(
    report: Dict[str, Any], text: str, top: int = 12, min_paragraph_chars: int = 30
) -> List[Dict[str, Any]]:
    """Pick prose paragraphs worth a semantic review.

    Filters out numeric/table-dominated blocks and headings (the heuristic used for the
    thesis test report), ranks remaining paragraphs by non-formatting content density,
    and returns up to ``top`` units. Raises ValueError if no suitable paragraph exists.
    """
    fmt_ids = _load_format_ids()
    matches = report.get("matches") or []
    content_matches = [m for m in matches if m.get("pattern_type") not in fmt_ids]
    candidates: List[tuple[float, Dict[str, Any]]] = []
    for idx, p in enumerate(report.get("paragraph_risk") or []):
        seg = text[p.get("char_start", 0):p.get("char_end", 0)]
        seg = seg or p.get("preview", "")
        nonspace = "".join(seg.split())
        n = max(len(nonspace), 1)
        cjk = sum(1 for ch in nonspace if "\u4e00" <= ch <= "\u9fff")
        digits = sum(ch.isdigit() for ch in nonspace)
        if p.get("char_count", len(seg)) < min_paragraph_chars:
            continue
        if cjk / n < 0.5 or digits / n > 0.15:
            continue  # skip numeric/table-dominated blocks and English-only blocks
        if re.match(r"^\s*[图表]\s*\d", seg) or "资料来源" in seg:
            continue  # figure/table captions
        if not re.search(r"[。！？]", seg):
            continue  # table-cell / list fragments without any sentence punctuation
        within = [
            m for m in content_matches
            if p.get("char_start", 0) <= m.get("char_start", -1) < p.get("char_end", 0)
        ]
        if not within:
            continue
        weighted = sum(_severity_weight(m.get("severity", "medium")) * float(m.get("weight", 0.5)) for m in within)
        density = round(min(100.0, weighted / (max(p.get("char_count", len(seg)), 100) / 100.0) * 10.0), 1)
        by_rule: Dict[str, int] = {}
        for m in within:
            by_rule[m.get("pattern_type", "")] = by_rule.get(m.get("pattern_type", ""), 0) + 1
        candidates.append(
            (
                density,
                {
                    "paragraph_index": p.get("index"),
                    "line_start": p.get("line_start"),
                    "line_end": p.get("line_end"),
                    "char_start": p.get("char_start"),
                    "char_end": p.get("char_end"),
                    "char_count": p.get("char_count", len(seg)),
                    "text": seg,
                    "rule_signals": {
                        "content_density": density,
                        "issue_count": len(within),
                        "top_rules": sorted(by_rule.items(), key=lambda kv: -kv[1])[:4],
                    },
                },
            )
        )
    candidates.sort(key=lambda item: (-item[0], item[1].get("paragraph_index", 0)))
    units = [u for _, u in candidates[: max(1, top)]]
    if not units:
        raise ValueError(
            "没有找到适合语义评审的散文段落（需要含非格式类规则命中、中文字符占比≥50%、"
            "数字占比≤15% 且长度≥30字的段落）。可以先用 detect_ai_patterns.py 检查文本，"
            "或调大 --top / 降低 --min-paragraph-chars。"
        )
    return units


def build_review_pack(
    report: Dict[str, Any], text: str, top: int = 12, *, source_name: str = "", min_paragraph_chars: int = 30
) -> Dict[str, Any]:
    units = select_review_units(report, text, top=top, min_paragraph_chars=min_paragraph_chars)
    return {
        "schema_version": SEMANTIC_SCHEMA_VERSION,
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "source": source_name or Path("input.txt").name,
        "report_schema": report.get("schema_version"),
        "instructions": INSTRUCTIONS,
        "rubric": RUBRIC,
        "verdict_rubric": {
            "keep": "自然、具体，基本不需要改写",
            "polish": "局部有模板腔/空泛处，可小改",
            "rewrite": "明显空泛、模板化或缺少证据，建议重写该段",
        },
        "output_schema": {
            "schema_version": "1.0",
            "reviewer": {"type": "host_model|api", "name": "评审模型/宿主名称", "notes": ""},
            "summary": {"overall": "low|medium|high", "comment": "整体印象（中文，1–3句）"},
            "items": [
                {
                    "paragraph_index": "<对应 units[].paragraph_index>",
                    "scores": {k: "1–5 的整数" for k in SEMANTIC_KEYS},
                    "verdict": "keep|polish|rewrite",
                    "reason": "中文理由",
                    "suggested_rewrite": "可选：只针对问题句的改写建议（不能改数字/引用）",
                }
            ],
            "global_findings": ["可选：全文层面的语义观察"],
        },
        "units": units,
    }


def make_result_template(pack: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "schema_version": SEMANTIC_SCHEMA_VERSION,
        "reviewer": {"type": "host_model", "name": "", "notes": "由宿主 LLM 或人工填写"},
        "summary": {"overall": "", "comment": ""},
        "items": [
            {
                "paragraph_index": u["paragraph_index"],
                "scores": {k: None for k in SEMANTIC_KEYS},
                "verdict": "",
                "reason": "",
                "suggested_rewrite": "",
            }
            for u in pack.get("units", [])
        ],
        "global_findings": [],
    }


def validate_review_result(result: Dict[str, Any], pack: Optional[Dict[str, Any]] = None) -> None:
    if not isinstance(result, dict):
        raise ValueError("review result 必须是 JSON 对象")
    items = result.get("items")
    if not isinstance(items, list) or not items:
        raise ValueError("review result 缺少非空 items 列表")
    allowed_ids = None
    if pack is not None:
        allowed_ids = {u.get("paragraph_index") for u in pack.get("units", [])}
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            raise ValueError(f"items[{i}] 必须是对象")
        if allowed_ids is not None and item.get("paragraph_index") not in allowed_ids:
            raise ValueError(f"items[{i}].paragraph_index 不在评审包 units 中: {item.get('paragraph_index')!r}")
        scores = item.get("scores")
        if not isinstance(scores, dict):
            raise ValueError(f"items[{i}].scores 必须是对象")
        for k in SEMANTIC_KEYS:
            v = scores.get(k)
            if not isinstance(v, int) or isinstance(v, bool) or not (1 <= v <= 5):
                raise ValueError(f"items[{i}].scores.{k} 必须是 1–5 的整数，当前: {v!r}")
        if item.get("verdict") not in VERDICTS:
            raise ValueError(f"items[{i}].verdict 必须是 {VERDICTS} 之一，当前: {item.get('verdict')!r}")
        if not isinstance(item.get("reason"), str) or not item.get("reason", "").strip():
            raise ValueError(f"items[{i}].reason 不能为空")
    # coverage: warn if result misses pack units (allowed, but track in summary)
    if allowed_ids is not None:
        missing = allowed_ids - {it.get("paragraph_index") for it in items}
        if missing:
            # Not an error: a reviewer may skip a unit; store note in summary by caller
            result.setdefault("_meta", {})["skipped_paragraph_indices"] = sorted(missing)


def summarize_review(result: Dict[str, Any]) -> Dict[str, Any]:
    items = result.get("items", [])
    n = len(items)
    avgs = {}
    for k in SEMANTIC_KEYS:
        vals = [it["scores"][k] for it in items]
        avgs[k] = round(sum(vals) / n, 2) if n else 0.0
    template_score = round(((avgs.get("template_tone", 1) - 1) / 4.0) * 100, 1) if n else 0.0
    if template_score >= 70:
        verdict = "high"
    elif template_score >= 40:
        verdict = "medium"
    else:
        verdict = "low"
    from collections import Counter
    verdict_counts = Counter(it.get("verdict") for it in items)
    return {
        "n_reviewed": n,
        "averages": avgs,
        "semantic_template_score": template_score,
        "semantic_verdict": verdict,
        "verdict_counts": dict(verdict_counts),
        "score_note": "semantic_template_score = (template_tone 平均分-1)/4×100，由 LLM 主观语义评分而来，不是任何平台的检测结果。",
    }


def apply_review(report: Dict[str, Any], result: Dict[str, Any], pack: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    validate_review_result(result, pack)
    summary = summarize_review(result)
    enriched = dict(report)
    enriched["semantic_review"] = {
        "schema_version": SEMANTIC_SCHEMA_VERSION,
        "reviewer": result.get("reviewer", {}),
        "summary": result.get("summary", {}),
        "averages": summary["averages"],
        "semantic_template_score": summary["semantic_template_score"],
        "semantic_verdict": summary["semantic_verdict"],
        "verdict_counts": summary["verdict_counts"],
        "score_note": summary["score_note"],
        "items": result.get("items", []),
        "global_findings": result.get("global_findings", []),
        "meta": result.get("_meta", {}),
    }
    return enriched


def format_semantic_section(report: Dict[str, Any]) -> str:
    sr = report.get("semantic_review")
    if not sr:
        return ""
    avg = sr.get("averages", {})
    lines = [
        "",
        "## 语义评审（LLM 主观评分）",
        "",
        f"- 评审者：{sr.get('reviewer', {}).get('name', '未注明')}（{sr.get('reviewer', {}).get('type', '')}）",
        f"- 整体语义模板腔分：**{sr.get('semantic_template_score')} / 100（{sr.get('semantic_verdict')}）**；"
        f"评审 {len(sr.get('items', []))} 段；verdict 分布：{sr.get('verdict_counts', {})}",
        f"- 维度均分：{avg}",
        f"- 说明：{sr.get('score_note', '')}",
        "",
        "| 段 | verdict | template_tone | specificity | evidence_support | logical_flow | author_voice | 理由 |",
        "|---:|---|---:|---:|---:|---:|---:|---|",
    ]
    for it in sr.get("items", []):
        s = it.get("scores", {})
        reason = str(it.get("reason", "")).replace("|", "\\|").replace("\n", " ")
        lines.append(
            f"| {it.get('paragraph_index')} | {it.get('verdict')} | {s.get('template_tone')} | {s.get('specificity')} | "
            f"{s.get('evidence_support')} | {s.get('logical_flow')} | {s.get('author_voice')} | {reason} |"
        )
    if sr.get("summary", {}).get("comment"):
        lines += ["", f"**整体评语**：{sr['summary']['comment']}"]
    if sr.get("global_findings"):
        lines.append("")
        for g in sr["global_findings"]:
            lines.append(f"- {g}")
    lines.append("")
    return "\n".join(lines)


def parse_llm_json(text: str) -> Dict[str, Any]:
    """Extract the JSON object from an LLM response (tolerates ```json fences)."""
    s = (text or "").strip()
    if s.startswith("```"):
        s = s.strip("`")
        if s.lower().startswith("json"):
            s = s[4:]
        s = s.strip()
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        start, end = s.find("{"), s.rfind("}")
        if start >= 0 and end > start:
            return json.loads(s[start:end + 1])
        raise ValueError("无法从 LLM 响应中解析 JSON 对象")


def build_chat_payload(pack: Dict[str, Any], model: str) -> Dict[str, Any]:
    prompt = (
        "请按以下 instructions 与 rubric，对 units 中的每个段落逐一评审。"
        "只输出一个 JSON 对象（符合 output_schema，包含 schema_version/reviewer/summary/items/global_findings）。\n\n"
        + json.dumps(
            {"instructions": pack.get("instructions"), "rubric": pack.get("rubric"),
             "verdict_rubric": pack.get("verdict_rubric"), "output_schema": pack.get("output_schema"),
             "units": pack.get("units")},
            ensure_ascii=False,
        )
    )
    return {
        "model": model,
        "temperature": 0.2,
        "messages": [
            {"role": "system", "content": "你是严谨的中文学术论文语义评审，只输出 JSON。"},
            {"role": "user", "content": prompt},
        ],
    }


def call_semantic_review_api(
    pack: Dict[str, Any], *, model: str, base_url: str = "https://api.deepseek.com/v1",
    api_key: str, timeout: int = 120,
) -> Dict[str, Any]:
    url = base_url.rstrip("/") + "/chat/completions"
    payload = json.dumps(build_chat_payload(pack, model), ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url, data=payload, method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:500]
        raise RuntimeError(f"LLM API HTTP {e.code}: {detail}") from e
    content = body["choices"][0]["message"]["content"]
    result = parse_llm_json(content)
    validate_review_result(result, pack)
    return result


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="语义评审（LLM）层：生成评审包 / 合并评审结果 / 可选调用 API")
    sub = parser.add_subparsers(dest="command", required=True)

    p_prepare = sub.add_parser("prepare", help="从检测报告生成语义评审包与结果模板（交给宿主 LLM 或人工填写）")
    p_prepare.add_argument("--report", required=True, help="detect_ai_patterns.py 输出的统一检测 JSON")
    p_prepare.add_argument("--text", required=True, help="检测时的文本文件（用于读取段落原文）")
    p_prepare.add_argument("--out", required=True, help="评审包输出路径 (JSON)")
    p_prepare.add_argument("--result-template", help="同时写出待填写的评审结果模板 JSON")
    p_prepare.add_argument("--top", type=int, default=12, help="选取语义评审段落数量（按内容类规则密度排序，默认 12）")
    p_prepare.add_argument("--min-paragraph-chars", type=int, default=30)

    p_apply = sub.add_parser("apply", help="把填好的语义评审结果合并进检测 JSON 并输出 Markdown 报告")
    p_apply.add_argument("--report", required=True, help="统一检测 JSON")
    p_apply.add_argument("--review", required=True, help="已填写的评审结果 JSON")
    p_apply.add_argument("--pack", help="评审包 JSON（用于校验 paragraph_index 范围）")
    p_apply.add_argument("--out", required=True, help="合并后的 JSON 输出路径")
    p_apply.add_argument("--out-md", help="同时输出带语义评审章节的 Markdown 报告")

    p_call = sub.add_parser("call", help="可选：调用 OpenAI 兼容 Chat Completions API 自动完成语义评审（需 API Key 环境变量）")
    p_call.add_argument("--pack", required=True, help="prepare 生成的评审包 JSON")
    p_call.add_argument("--out", required=True, help="评审结果 JSON 输出路径")
    p_call.add_argument("--model", required=True, help="模型名（如 deepseek-chat 等，按你的服务商填写）")
    p_call.add_argument("--base-url", default="https://api.deepseek.com/v1", help="OpenAI 兼容 API 基地址")
    p_call.add_argument("--api-key-env", default="LLM_API_KEY", help="存放 API Key 的环境变量名（默认 LLM_API_KEY）")

    args = parser.parse_args(argv)

    try:
        if args.command == "prepare":
            report = json.loads(Path(args.report).read_text(encoding="utf-8"))
            text = Path(args.text).read_text(encoding="utf-8")
            pack = build_review_pack(report, text, top=args.top, source_name=Path(args.text).name, min_paragraph_chars=args.min_paragraph_chars)
            pack["_prepare_options"] = {"min_paragraph_chars": args.min_paragraph_chars}
            Path(args.out).parent.mkdir(parents=True, exist_ok=True)
            Path(args.out).write_text(json.dumps(pack, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"✅ 语义评审包已生成：{args.out}（{len(pack['units'])} 段）")
            if args.result_template:
                Path(args.result_template).parent.mkdir(parents=True, exist_ok=True)
                Path(args.result_template).write_text(
                    json.dumps(make_result_template(pack), ensure_ascii=False, indent=2), encoding="utf-8"
                )
                print(f"✅ 结果模板已生成：{args.result_template}（由宿主 LLM 或人工填写后 apply）")
            return 0

        if args.command == "apply":
            report = json.loads(Path(args.report).read_text(encoding="utf-8"))
            result = json.loads(Path(args.review).read_text(encoding="utf-8"))
            pack = json.loads(Path(args.pack).read_text(encoding="utf-8")) if args.pack else None
            enriched = apply_review(report, result, pack)
            Path(args.out).parent.mkdir(parents=True, exist_ok=True)
            Path(args.out).write_text(json.dumps(enriched, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"✅ 已合并语义评审：{args.out}；语义模板腔分 {enriched['semantic_review']['semantic_template_score']}/100（{enriched['semantic_review']['semantic_verdict']}）")
            if args.out_md:
                from scripts.detect_ai_patterns import format_markdown_report

                md = format_markdown_report(enriched) + format_semantic_section(enriched)
                Path(args.out_md).write_text(md, encoding="utf-8")
                print(f"✅ 含语义评审的 Markdown 报告已生成：{args.out_md}")
            return 0

        if args.command == "call":
            import os

            pack = json.loads(Path(args.pack).read_text(encoding="utf-8"))
            api_key = os.environ.get(args.api_key_env)
            if not api_key:
                print(f"错误：未找到环境变量 {args.api_key_env} 的 API Key。", file=sys.stderr)
                return 2
            result = call_semantic_review_api(pack, model=args.model, base_url=args.base_url, api_key=api_key)
            result.setdefault("reviewer", {})["type"] = "api"
            result["reviewer"].setdefault("name", args.model)
            validate_review_result(result, pack)
            Path(args.out).parent.mkdir(parents=True, exist_ok=True)
            Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"✅ API 语义评审结果已保存：{args.out}")
            return 0
    except Exception as e:
        print(f"错误: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
