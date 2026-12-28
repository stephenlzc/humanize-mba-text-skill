#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE

"""改写留痕（Revision Provenance Log）。

每次改写生成一条可审计记录：时间、工具与版本、宿主模型、用途与章节、输入/输出哈希、
改动幅度、事实锚点校验结果，以及（如适用）Word 修订稿路径与自检结果。

支持高校 2026 年新规中常见的「AI 使用电子档案 / 多版本修改痕迹留存」要求：
    python3 scripts/revision_log.py --original before.txt --revised after.txt \
        --log revision_log.jsonl --markdown 留痕报告.md --disclosure-out 声明草稿.md \
        --model "你的宿主模型名" --section "第3章 问题分析" --school "XX大学"

也可仅从已有日志重新导出报告（不新增记录）：
    python3 scripts/revision_log.py --from-log revision_log.jsonl --markdown 留痕报告.md --disclosure-out 声明.md
"""

from __future__ import annotations

import argparse
from datetime import datetime
import difflib
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.fact_guard import compare_anchors, render_fact_check_markdown  # noqa: E402
from scripts.ai_disclosure import render_disclosure, read_flat_kv_config  # noqa: E402

TOOL_NAME = "humanize-mba-text"
TOOL_VERSION = "2.6.0"
TOOL_REPO = "https://github.com/stephenlzc/humanize-mba-text-skill"
DEFAULT_PURPOSE = "学位论文语言表达润色（减少模板化句式与套话）"


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _auto_sections(text: str) -> List[str]:
    found: List[str] = []
    for m in re.finditer(r"第[一二三四五六七八九十百\d]{1,4}章[^\n，。；]{0,24}", text):
        title = m.group(0).strip()
        if title not in found:
            found.append(title)
        if len(found) >= 5:
            break
    return found or ["（未自动识别章节名，建议用 --section 补充）"]


def _change_metrics(original: str, revised: str) -> Dict[str, Any]:
    # 对超长文本采用按行比对，避免 O(N*M) 退化
    if max(len(original), len(revised)) > 60000:
        a, b = original.splitlines(), revised.splitlines()
        sm = difflib.SequenceMatcher(a=a, b=b, autojunk=True)
        matched = sum(m.size for m in sm.get_matching_blocks())
        ratio = 1.0 - (matched / max(len(a), len(b), 1))
        scope = "line_level_large_text"
    else:
        sm = difflib.SequenceMatcher(a=original, b=revised, autojunk=False)
        ratio = 1.0 - sm.ratio()
        scope = "char_level"
    diff_summary = {"equal": 0, "replace": 0, "insert": 0, "delete": 0}
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(
        a=original.splitlines(), b=revised.splitlines(), autojunk=False
    ).get_opcodes():
        if tag in diff_summary:
            diff_summary[tag] += max(i2 - i1, j2 - j1) if tag == "replace" else (i2 - i1 if tag == "delete" else (j2 - j1 if tag == "insert" else i2 - i1))
    return {
        "original_chars": len(original),
        "revised_chars": len(revised),
        "change_ratio": round(max(0.0, min(1.0, ratio)), 4),
        "change_scope": scope,
        "line_changes": diff_summary,
    }


def build_revision_entry(
    original: str,
    revised: str,
    fact_report,
    *,
    model: str = "unspecified",
    purpose: str = DEFAULT_PURPOSE,
    sections: Optional[List[str]] = None,
    input_names: Optional[Dict[str, str]] = None,
    redline_info: Optional[Dict[str, Any]] = None,
    notes: str = "",
    timestamp: Optional[str] = None,
) -> Dict[str, Any]:
    ts = timestamp or datetime.now().astimezone().isoformat(timespec="seconds")
    date_part = ts[:10]
    oh, rh = _sha256(original), _sha256(revised)
    entry_id = _sha256(f"{ts}|{oh}|{rh}")[:12]
    return {
        "record_schema": "1.0",
        "entry_id": entry_id,
        "timestamp": ts,
        "date": date_part,
        "tool": {"name": TOOL_NAME, "version": TOOL_VERSION, "repository": TOOL_REPO},
        "model": model or "unspecified",
        "purpose": purpose,
        "sections": list(sections) if sections else _auto_sections(original),
        "input_files": input_names or {},
        "hashes": {"original_sha256": oh, "revised_sha256": rh},
        "metrics": _change_metrics(original, revised),
        "fact_check": fact_report.to_dict(),
        "redline_docx": redline_info or {},
        "notes": notes,
        "audit_note": "本记录用于 AI 辅助过程留痕；请与原始草稿、修改稿一并妥善保存，具体披露格式以学校最新文件为准。",
    }


def append_revision_log(entry: Dict[str, Any], log_path: str | Path) -> Path:
    p = Path(log_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as fp:
        fp.write(json.dumps(entry, ensure_ascii=False, separators=(",", ":")) + "\n")
    return p


def load_revision_log(log_path: str | Path) -> List[Dict[str, Any]]:
    p = Path(log_path)
    if not p.exists():
        return []
    rows: List[Dict[str, Any]] = []
    for lineno, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as e:
            raise ValueError(f"留痕日志第 {lineno} 行不是合法 JSON：{e}") from e
    return rows


def render_revision_log_markdown(entries: List[Dict[str, Any]], title: str = "AI 辅助改写留痕报告") -> str:
    lines = [
        f"# {title}",
        "",
        "> 本报告由 `scripts/revision_log.py` 从留痕日志生成，用于个人存档与按学校要求说明修改过程。"
        "请妥善保管原稿、改写稿与 `revision_log.jsonl`；正式披露措辞请以本校模板为准。",
        "",
        "## 修改记录总表",
        "",
        "| # | 时间 | 工具版本 | 模型/宿主 | 涉及章节 | 字数(原→改) | 改动幅度 | 硬锚点保留 | 结论校验 | Word 修订稿 |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for i, e in enumerate(entries, 1):
        m = e.get("metrics") or {}
        fc = e.get("fact_check") or {}
        rate = float((fc.get("anchor_stats") or {}).get("preservation_rate", 1.0))
        tool_v = (e.get("tool") or {}).get("version", "?")
        rl = e.get("redline_docx") or {}
        rl_cell = (f"✅ {rl.get('path', '')}（自检通过）" if rl.get("verified") else "—")
        sec = "、".join(e.get("sections") or [])[:28]
        lines.append(
            f"| {i} | {str(e.get('date', ''))[:10]} | v{tool_v} | {e.get('model', '—')} | {sec} | "
            f"{m.get('original_chars', 0)}→{m.get('revised_chars', 0)} | {float(m.get('change_ratio', 0)):.1%} | "
            f"{rate:.1%} | {'✅ 通过' if fc.get('passed') else '❌ 未通过'} | {rl_cell} |"
        )
    lines.append("")

    # Detail sections for entries that had missing anchors or warnings
    flagged = [e for e in entries if not (e.get("fact_check") or {}).get("passed") or (e.get("fact_check") or {}).get("warnings")]
    if flagged:
        lines += ["## 需要人工重点复核的记录明细", ""]
        for e in flagged:
            lines.append(f"### 记录 `{e.get('entry_id', '')}`（{e.get('timestamp', '')[:19]}）")
            lines.append("")
            lines.append(render_fact_check_markdown(e["fact_check"]))
            lines.append("")
    return "\n".join(lines)


def process_revision(
    original_text: str,
    revised_text: str,
    *,
    model: str = "unspecified",
    purpose: str = DEFAULT_PURPOSE,
    sections: Optional[List[str]] = None,
    log_path: Optional[str | Path] = None,
    markdown_path: Optional[str | Path] = None,
    disclosure_out: Optional[str | Path] = None,
    disclosure_template: str = "generic_statement",
    school: str = "",
    author_name: str = "",
    config_path: Optional[str | Path] = None,
    templates_path: Optional[str | Path] = None,
    input_names: Optional[Dict[str, str]] = None,
    redline_info: Optional[Dict[str, Any]] = None,
    notes: str = "",
    timestamp: Optional[str] = None,
) -> Dict[str, Any]:
    fact = compare_anchors(original_text, revised_text)
    entry = build_revision_entry(
        original_text,
        revised_text,
        fact,
        model=model,
        purpose=purpose,
        sections=sections,
        input_names=input_names,
        redline_info=redline_info,
        notes=notes,
        timestamp=timestamp,
    )
    if log_path:
        append_revision_log(entry, log_path)
        all_entries = load_revision_log(log_path)
    else:
        all_entries = [entry]

    cfg: Dict[str, str] = {}
    if config_path:
        cfg = read_flat_kv_config(config_path)
    eff_school = school or cfg.get("school") or cfg.get("school_name") or ""
    eff_author = author_name or cfg.get("author") or cfg.get("author_name") or cfg.get("student_name") or ""
    eff_model = model if model and model != "unspecified" else cfg.get("model", model)

    written: Dict[str, str] = {}
    if markdown_path:
        Path(markdown_path).parent.mkdir(parents=True, exist_ok=True)
        Path(markdown_path).write_text(render_revision_log_markdown(all_entries), encoding="utf-8")
        written["markdown"] = str(markdown_path)
    if disclosure_out:
        text = render_disclosure(
            disclosure_template,
            school=eff_school,
            author_name=eff_author,
            model=eff_model,
            purpose=purpose,
            sections=sections or entry["sections"],
            log_entries=all_entries,
            templates_path=Path(templates_path) if templates_path else None,
        )
        Path(disclosure_out).parent.mkdir(parents=True, exist_ok=True)
        Path(disclosure_out).write_text(text, encoding="utf-8")
        written["disclosure"] = str(disclosure_out)
    if log_path:
        written["log"] = str(log_path)

    return {"entry": entry, "fact_check": fact, "all_entries": all_entries, "written": written}


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="AI 辅助改写留痕：生成事实校验、JSONL 留痕、Markdown 留痕报告与 AI 使用声明草稿")
    parser.add_argument("--original", "-o", help="改写前原文 .txt")
    parser.add_argument("--revised", "-r", help="改写后文本 .txt")
    parser.add_argument("--from-log", help="仅从已有 revision_log.jsonl 重新导出报告，不新增记录")
    parser.add_argument("--log", help="追加写入的 JSONL 留痕文件路径（建议固定用项目外的存档路径或 revision_log.jsonl）")
    parser.add_argument("--markdown", help="输出 Markdown 留痕报告路径")
    parser.add_argument("--disclosure-out", help="输出 AI 使用声明草稿路径")
    parser.add_argument("--template", default="generic_statement", help="声明模板 id（默认 generic_statement）")
    parser.add_argument("--templates", help="自定义声明模板 TOML 路径（覆盖内置模板文件）")
    parser.add_argument("--model", default="unspecified", help="宿主实际调用的模型名称（建议如实填写以便声明披露）")
    parser.add_argument("--purpose", default=DEFAULT_PURPOSE, help="使用目的说明")
    parser.add_argument("--section", dest="sections", action="append", help="涉及章节（可多次传入）")
    parser.add_argument("--school", default="", help="学校全称")
    parser.add_argument("--author-name", default="", help="论文作者姓名（声明落款）")
    parser.add_argument("--config", help="扁平 key: value 配置文件（支持 school/author/model 字段）")
    parser.add_argument("--notes", default="", help="附加备注")
    parser.add_argument("--strict", action="store_true", help="事实锚点校验未通过时返回退出码 1")
    args = parser.parse_args(argv)

    try:
        if args.from_log:
            entries = load_revision_log(args.from_log)
            if not args.markdown and not args.disclosure_out:
                print("错误: --from-log 需至少搭配 --markdown 或 --disclosure-out 之一。", file=sys.stderr)
                return 2
            if args.markdown:
                Path(args.markdown).parent.mkdir(parents=True, exist_ok=True)
                Path(args.markdown).write_text(render_revision_log_markdown(entries), encoding="utf-8")
                print(f"已导出留痕报告: {args.markdown}")
            if args.disclosure_out:
                text = render_disclosure(args.template, school=args.school, author_name=args.author_name, model=args.model if args.model != "unspecified" else "", log_entries=entries, templates_path=Path(args.templates) if args.templates else None)
                Path(args.disclosure_out).parent.mkdir(parents=True, exist_ok=True)
                Path(args.disclosure_out).write_text(text, encoding="utf-8")
                print(f"已导出声明草稿: {args.disclosure_out}")
            return 0

        if not args.original or not args.revised:
            print("错误: 记录新改写必须提供 --original 和 --revised（或使用 --from-log）。", file=sys.stderr)
            return 2

        orig_text = Path(args.original).read_text(encoding="utf-8")
        rev_text = Path(args.revised).read_text(encoding="utf-8")
        res = process_revision(
            orig_text,
            rev_text,
            model=args.model,
            purpose=args.purpose,
            sections=args.sections,
            log_path=args.log,
            markdown_path=args.markdown,
            disclosure_out=args.disclosure_out,
            disclosure_template=args.template,
            school=args.school,
            author_name=args.author_name,
            config_path=args.config,
            templates_path=args.templates,
            input_names={"original": Path(args.original).name, "revised": Path(args.revised).name},
            notes=args.notes,
        )
    except Exception as e:
        print(f"错误: {e}", file=sys.stderr)
        return 2

    print(res["fact_check"].summary_text())
    for k, v in res["written"].items():
        print(f"  - {k}: {v}")
    return 1 if (args.strict and not res["fact_check"].passed) else 0


if __name__ == "__main__":
    sys.exit(main())
