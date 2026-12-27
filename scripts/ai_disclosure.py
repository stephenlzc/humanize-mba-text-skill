#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE

"""AI 工具使用声明草稿生成器。

根据学校要求选择模板（通用声明 / 简短脚注 / 单独成页声明 / 未使用声明），
并可自动读取 `revision_log.jsonl` 汇总真实的工具版本、使用日期、章节、修改次数
与事实锚点核验结果，避免手填时漏项或凭记忆乱写。

命令行示例：
    python3 scripts/ai_disclosure.py --template generic_statement --school "XX大学" --author "张三" -o 声明.md
    python3 scripts/ai_disclosure.py --template declaration_page --log revision_log.jsonl --school "XX大学" -o 声明.md
    python3 scripts/ai_disclosure.py --list-templates
"""

from __future__ import annotations

import argparse
from datetime import date as _date
import json
from pathlib import Path
import sys
import tomllib
from string import Template
from typing import Any, Dict, List, Optional

DEFAULT_TEMPLATES_PATH = Path(__file__).resolve().parent.parent / "references" / "ai-disclosure-templates.toml"
DEFAULT_TOOL_NAME = "humanize-mba-text"
DEFAULT_TOOL_VERSION = "2.3.0"
DEFAULT_DEVELOPER = "stephenlzc (Big Stephen)"
DEFAULT_REPO = "https://github.com/stephenlzc/humanize-mba-text-skill"

_TEMPLATE_CACHE: Optional[Dict[str, Any]] = None


def load_templates(path: Optional[Path] = None) -> Dict[str, Any]:
    global _TEMPLATE_CACHE
    p = Path(path) if path else DEFAULT_TEMPLATES_PATH
    if path is None and _TEMPLATE_CACHE is not None:
        return _TEMPLATE_CACHE
    with p.open("rb") as fp:
        data = tomllib.load(fp)
    if path is None:
        _TEMPLATE_CACHE = data
    return data


def read_flat_kv_config(path: str | Path) -> Dict[str, str]:
    """Read a flat `key: value` YAML-like or JSON config file (stdlib only).

    Useful for picking up `school` / `school_name` / `author` from sister skill's
    `school-format.yaml` without requiring PyYAML. Only top-level scalar lines
    matching ``key: value`` (no indentation) are read; nested blocks are skipped.
    """
    p = Path(path)
    text = p.read_text(encoding="utf-8")
    if p.suffix.lower() == ".json":
        raw = json.loads(text)
        return {str(k): str(v) for k, v in raw.items() if isinstance(v, (str, int, float))}
    result: Dict[str, str] = {}
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        # Top-level key only (no leading whitespace); skip list items "- ..."
        if line[:1] in (" ", "\t") or line.lstrip().startswith("-"):
            continue
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        k, v = k.strip(), v.strip()
        if not k or not v or v in ("{}", "[]") or v.startswith(("|", ">")):
            continue
        if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
            v = v[1:-1]
        result[k] = v
    return result


def _summarize_logs(log_entries: List[Dict[str, Any]]) -> Dict[str, Any]:
    dates = sorted({str(e.get("date", ""))[:10] for e in log_entries if e.get("date")})
    models = sorted({str((e.get("model") or {}).get("name", "")) if isinstance(e.get("model"), dict) else str(e.get("model", "")) for e in log_entries if e.get("model")})
    models = [m for m in models if m and m != "unspecified"]
    sections: List[str] = []
    for e in log_entries:
        for s in e.get("sections") or []:
            if s and s not in sections:
                sections.append(str(s))
    total_chars = sum(int((e.get("metrics") or {}).get("original_chars", 0)) for e in log_entries)
    failed_checks = sum(1 for e in log_entries if not (e.get("fact_check") or {}).get("passed", False))
    rates = [
        float((e.get("fact_check") or {}).get("anchor_stats", {}).get("preservation_rate", 1.0))
        for e in log_entries
        if e.get("fact_check")
    ]
    avg_rate = sum(rates) / len(rates) if rates else 1.0

    if not dates:
        usage_dates = ""
    elif len(dates) == 1:
        usage_dates = dates[0]
    else:
        usage_dates = f"{dates[0]} 至 {dates[-1]}"

    usage_summary = (
        f"本人在论文草稿完成后，共使用工具进行 {len(log_entries)} 次表达润色辅助，累计处理约 {total_chars} 字原稿。"
        f"每次均向工具提供本人已写好的论文段落，由其按改写清单给出修改建议或修改稿，再由本人逐句筛选、修改后采纳。"
        f"工具输入不包含未授权的企业涉密原始数据；未使用工具生成研究数据、访谈记录或参考文献。"
    )
    if not log_entries:
        usage_summary = (
            "本人在论文草稿完成后，将部分段落的文字提供给工具进行表达润色辅助，"
            "由其指出模板化表述并给出修改建议，再由本人逐句审阅、修改后采纳；"
            "未使用工具生成研究数据、访谈记录或参考文献。"
        )

    if failed_checks:
        fact_status = (
            f"⚠️ 历史留痕中有 {failed_checks}/{len(log_entries)} 次自动锚点校验未通过"
            f"（平均硬锚点保留率 {avg_rate:.1%}）。提交声明前请先修正这些版本并确保复核通过！"
        )
    elif log_entries:
        fact_status = (
            f"共 {len(log_entries)} 次改写记录的事实锚点自动校验全部通过（平均硬锚点保留率 {avg_rate:.1%}）；"
            "所有数字、百分比、引用编号、图表编号及否定结论均与本人原稿核对一致。"
        )
    else:
        fact_status = (
            "本人已对润色前后的数字、百分比、年份、文献引用编号、图表编号及否定结论逐项人工核对，"
            "确保工具未新增数据、未遗漏引用、未改变结论方向。"
        )

    rows = [
        "| 序号 | 日期 | 使用环节/章节 | 原稿字数 | 改动幅度 | 事实锚点校验 |",
        "|---|---|---|---|---|---|",
    ]
    for i, e in enumerate(log_entries[-20:], 1):
        sec_txt = "、".join(e.get("sections") or ["未注明"])[:40]
        m = e.get("metrics") or {}
        passed = (e.get("fact_check") or {}).get("passed", False)
        redline = e.get("redline_docx") or {}
        rl_note = "；含 Word 修订稿" if redline.get("verified") else ""
        rows.append(
            f"| {i} | {e.get('date', '')[:10]} | {sec_txt} | {m.get('original_chars', 0)} | "
            f"{float(m.get('change_ratio', 0)):.1%} | {'✅ 通过' if passed else '❌ 未通过'}{rl_note} |"
        )
    if len(log_entries) > 20:
        rows.append(f"\n（仅列出最近 20 条，完整 {len(log_entries)} 条记录见随附 `revision_log.jsonl`。）")
    log_table = "\n".join(rows) if log_entries else "（未提供 revision_log.jsonl 记录；正式声明可按学校要求附修改稿对照表。）"

    return {
        "dates": dates,
        "usage_dates": usage_dates,
        "models": models,
        "sections_list": sections,
        "usage_summary": usage_summary,
        "fact_check_status_line": fact_status,
        "log_table": log_table,
        "all_fact_passed": failed_checks == 0,
    }


def render_disclosure(
    template_id: str = "generic_statement",
    *,
    school: str = "",
    author_name: str = "",
    tool_name: str = DEFAULT_TOOL_NAME,
    tool_version: str = DEFAULT_TOOL_VERSION,
    developer: str = DEFAULT_DEVELOPER,
    model: str = "",
    usage_dates: str = "",
    sections: Optional[List[str]] = None,
    purpose: str = "学位论文部分章节的语言表达润色（减少模板化句式与套话、改善段落衔接）",
    date: Optional[str] = None,
    log_entries: Optional[List[Dict[str, Any]]] = None,
    templates_path: Optional[Path] = None,
) -> str:
    tpl_data = load_templates(templates_path)
    templates = tpl_data.get("templates", {})
    if template_id not in templates:
        raise ValueError(f"未知模板 id '{template_id}'，可选：{', '.join(sorted(templates.keys()))}")

    summary = _summarize_logs(log_entries or [])
    resolved_model = model or ("、".join(summary["models"]) if summary["models"] else "（请补充实际调用的模型名称）")
    resolved_dates = usage_dates or summary["usage_dates"] or (date or _date.today().isoformat())
    resolved_sections = sections or summary["sections_list"] or ["（请填写具体章节或段落范围）"]

    mapping = {
        "school": school or "________大学（请填写学校全称）",
        "author_name": author_name or "____________（手写签名）",
        "tool_name": tool_name,
        "tool_version": tool_version,
        "developer": developer,
        "model": resolved_model,
        "usage_dates": resolved_dates,
        "purpose": purpose,
        "sections": "、".join(resolved_sections),
        "usage_summary": summary["usage_summary"],
        "fact_check_status_line": summary["fact_check_status_line"],
        "log_table": summary["log_table"],
        "date": date or _date.today().isoformat(),
    }
    body = templates[template_id]["body"]
    # Strip leading blank line for tidy markdown
    return Template(body.strip()).safe_substitute(mapping) + "\n"


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="按模板生成 AI 工具使用声明草稿（支持读取 revision_log.jsonl 自动填充）")
    parser.add_argument("--template", "-T", default="generic_statement", help="模板 id（默认 generic_statement）")
    parser.add_argument("--list-templates", action="store_true", help="列出所有可用模板 id 与名称")
    parser.add_argument("--school", help="学校名称")
    parser.add_argument("--author", dest="author_name", help="作者姓名（留空则输出签名空栏）")
    parser.add_argument("--tool-name", default=DEFAULT_TOOL_NAME)
    parser.add_argument("--tool-version", default=DEFAULT_TOOL_VERSION)
    parser.add_argument("--developer", default=DEFAULT_DEVELOPER)
    parser.add_argument("--model", help="实际使用的模型名称（不传则从留痕日志提取）")
    parser.add_argument("--section", dest="sections", action="append", help="涉及的章节（可多次传入）")
    parser.add_argument("--purpose", default=None, help="使用目的描述")
    parser.add_argument("--date", help="声明日期 YYYY-MM-DD（默认今天）")
    parser.add_argument("--config", help="扁平 key: value 配置文件（如姐妹项目的 school-format.yaml 或 .json），支持 school/school_name、author、model 键")
    parser.add_argument("--log", dest="log_path", help="revision_log.jsonl 路径，自动汇总日期、章节、模型与核验记录")
    parser.add_argument("--templates", help="自定义声明模板 TOML 路径（学校专用措辞时可覆盖默认）")
    parser.add_argument("--output", "-o", help="输出 Markdown 文件路径（不传则输出到 stdout）")
    args = parser.parse_args(argv)

    if args.list_templates:
        data = load_templates(Path(args.templates) if args.templates else None)
        for tid, t in sorted(data.get("templates", {}).items()):
            print(f"{tid}\t{t.get('name', '')} [{t.get('kind', '')}]")
        return 0

    cfg: Dict[str, str] = {}
    if args.config:
        try:
            cfg = read_flat_kv_config(args.config)
        except Exception as e:
            print(f"错误: 无法读取配置文件 {args.config} - {e}", file=sys.stderr)
            return 2

    log_entries: List[Dict[str, Any]] = []
    if args.log_path:
        try:
            log_entries = [
                json.loads(line)
                for line in Path(args.log_path).read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
        except Exception as e:
            print(f"错误: 无法读取留痕日志 {args.log_path} - {e}", file=sys.stderr)
            return 2

    school = args.school or cfg.get("school") or cfg.get("school_name") or cfg.get("university") or ""
    author_name = args.author_name or cfg.get("author") or cfg.get("author_name") or cfg.get("student_name") or ""
    model = args.model or cfg.get("model") or ""
    purpose = args.purpose or "学位论文部分章节的语言表达润色（减少模板化句式与套话、改善段落衔接）"

    try:
        text = render_disclosure(
            args.template,
            school=school,
            author_name=author_name,
            tool_name=args.tool_name,
            tool_version=args.tool_version,
            developer=args.developer,
            model=model,
            sections=args.sections,
            purpose=purpose,
            date=args.date,
            log_entries=log_entries,
            templates_path=Path(args.templates) if args.templates else None,
        )
    except ValueError as e:
        print(f"错误: {e}", file=sys.stderr)
        return 2

    if args.output:
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output).write_text(text, encoding="utf-8")
        print(f"✅ 声明草稿已生成（请按学校规定核对后签署）: {args.output}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
