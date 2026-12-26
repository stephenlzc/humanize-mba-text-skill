#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE

"""Word 原生修订稿（Track Changes）一体化流水线。

内嵌 docx-trackdiff v1.0.0 引擎（scripts/vendor/docx_trackdiff，MIT 协议），
无需另外安装 docx-trackdiff 工具，只需本机有 `lxml`（生成 .docx 修订稿时才懒加载）。
文本提取与重建使用纯标准库（zipfile + XML），零额外依赖。

两种输入方式：
1) 改后的 Word 文件（最推荐，完整保留学校模板的样式/表格/图片）：
   python3 scripts/docx_redline.py redline --old draft.docx --revised revised.docx -o tracked.docx
2) 从旧 docx 提取纯文本给 Agent 改写后生成：
   python3 scripts/docx_redline.py extract draft.docx -o draft.txt
   # ... Agent 基于 draft.txt 改写成 revised.txt（保留原有数字与引用）...
   python3 scripts/docx_redline.py redline --old draft.docx --revised revised.txt -o tracked.docx \
       --log revision_log.jsonl --markdown 留痕报告.md --disclosure-out 使用声明.md

每次 redline 都会自动执行：
- docx-trackdiff 对比生成 <w:ins>/<w:del> 原生修订 + 开启 w:trackChanges；
- 官方 7 项机器自检（接受全部修订 == 新稿、拒绝全部修订 == 原稿、图片字节保留等），
  自检不通过则删除输出文件并报错退出（绝不交付未验证的修订稿）；
- 对原文与改后文本运行 fact_guard 事实锚点校验；
- 可选追加 revision_log.jsonl、导出 Markdown 留痕报告与 AI 使用声明草稿。
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
import re
import sys
import tempfile
from typing import Any, Dict, Optional
from xml.sax.saxutils import escape
import zipfile
import xml.etree.ElementTree as ET

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W = f"{{{W_NS}}}"


def extract_docx_text(path: str | Path) -> str:
    """Extract paragraph text from a .docx (skips w:delText automatically).

    Returns paragraphs joined by a blank line (`\n\n`), matching `text_to_docx`
    paragraph boundaries so extract -> edit -> text_to_docx is lossless in count.
    """
    with zipfile.ZipFile(path) as zf:
        xml_bytes = zf.read("word/document.xml")
    root = ET.fromstring(xml_bytes)
    body = root.find(f"{W}body")
    if body is None:
        return ""
    paras = []
    for p in body.iter(f"{W}p"):
        parts = []
        for el in p.iter():
            if el.tag == f"{W}t" and el.text:
                parts.append(el.text)
            elif el.tag == f"{W}tab":
                parts.append("\t")
        txt = "".join(parts).strip()
        if txt:
            paras.append(txt)
    return "\n\n".join(paras)


_CONTENT_TYPES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
    '<Override PartName="/word/settings.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml"/>'
    '</Types>'
)
_ROOT_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
    '</Relationships>'
)
_DOC_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"></Relationships>'
)
_SETTINGS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    f'<w:settings xmlns:w="{W_NS}"><w:zoom w:percent="100"/></w:settings>'
)


def _is_cjk(ch: str) -> bool:
    return "\u4e00" <= ch <= "\u9fff"


def text_to_docx(text: str, out_path: str | Path) -> Path:
    """Build a minimal, valid .docx from plain text (stdlib only).

    Paragraphs are separated by blank lines; single line breaks inside a block
    are joined (no space when adjacent to CJK).
    """
    raw_blocks = re.split(r"\n\s*\n", text.strip()) if text.strip() else []
    paras = []
    for blk in raw_blocks:
        parts = [ln.strip() for ln in blk.splitlines() if ln.strip()]
        merged = ""
        for ln in parts:
            if merged and not (_is_cjk(merged[-1]) or _is_cjk(ln[0])):
                merged += " "
            merged += ln
        if merged:
            paras.append(merged)
    if not paras:
        paras = [""]

    p_xml = []
    for p in paras:
        safe = escape(p, {'"': "&quot;"})
        p_xml.append(f'<w:p><w:r><w:t xml:space="preserve">{safe}</w:t></w:r></w:p>')
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:document xmlns:w="{W_NS}"><w:body>'
        + "".join(p_xml)
        + '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/></w:sectPr></w:body></w:document>'
    )
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", _CONTENT_TYPES)
        zf.writestr("_rels/.rels", _ROOT_RELS)
        zf.writestr("word/document.xml", document)
        zf.writestr("word/settings.xml", _SETTINGS)
        zf.writestr("word/_rels/document.xml.rels", _DOC_RELS)
    return out


def _load_engine():
    try:
        from scripts.vendor.docx_trackdiff.compare import compare_docx
        from scripts.vendor.docx_trackdiff.verify import verify_docx
    except ImportError as e:
        raise RuntimeError(
            "生成 Word 修订稿需要第三方库 lxml（内嵌的 docx-trackdiff 引擎依赖它）。"
            "请运行：python3 -m pip install lxml，然后重试。"
        ) from e
    return compare_docx, verify_docx


def generate_redline(
    old_docx: str | Path,
    revised: str | Path | None = None,
    out_docx: str | Path = "tracked.docx",
    *,
    revised_text: Optional[str] = None,
    author: str = "humanize-mba-text",
    date: Optional[str] = None,
    threshold: float = 0.45,
) -> Dict[str, Any]:
    """Generate and machine-verify a native Track Changes .docx.

    ``revised`` may be a `.docx` file (preferred, preserves formatting/images) or a
    `.txt` file; alternatively pass raw text via ``revised_text``.
    """
    old_path = Path(old_docx)
    if not old_path.is_file():
        raise FileNotFoundError(f"原稿 .docx 不存在: {old_path}")

    date_iso = date or (datetime.now(timezone.utc).strftime("%Y-%m-%dT00:00:00Z"))
    compare_docx, verify_docx = _load_engine()
    orig_text = extract_docx_text(old_path)
    out_path = Path(out_docx)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    if revised_text is None and revised is None:
        raise ValueError("必须提供 revised 文件路径或 revised_text 文本")

    def _build_and_verify(new_path: Path, rev_txt: str) -> Dict[str, Any]:
        cmp_info = compare_docx(old_path, new_path, out_path, author=author, date=date_iso, threshold=threshold)
        ver_info = verify_docx(out_path, old_path, new_path)
        if not ver_info["passed"]:
            # Never leave an unverified redline on disk to be mistaken for valid output.
            if out_path.exists():
                out_path.unlink()
            failed = [c["name"] for c in ver_info["checks"] if not c["passed"]]
            raise RuntimeError(f"修订稿未通过机器自检（已删除不合格文件）：{'; '.join(failed)}")
        return {
            "output": str(out_path),
            "author": author,
            "date": date_iso,
            "stats": cmp_info["stats"],
            "revision_ids": cmp_info["revision_ids"],
            "verification": ver_info,
            "verified": True,
            "original_text": orig_text,
            "revised_text": rev_txt,
        }

    rev_path: Optional[Path] = None
    if revised_text is None and revised is not None:
        rev_path = Path(revised)
        if not rev_path.is_file():
            raise FileNotFoundError(f"改写后文件不存在: {rev_path}")

    if revised_text is None and rev_path is not None and rev_path.suffix.lower() == ".docx":
        rev_text = extract_docx_text(rev_path)
        out_info = _build_and_verify(rev_path, rev_text)
        out_info["input_mode"] = "docx"
        return out_info

    text_value = revised_text if revised_text is not None else rev_path.read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="mba_redline_") as tmp:
        tmp_docx = Path(tmp) / "revised_from_text.docx"
        text_to_docx(text_value, tmp_docx)
        result = _build_and_verify(tmp_docx, text_value)
        result["input_mode"] = "text"
        return result


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Word 原生修订稿一体化生成（内嵌 docx-trackdiff + 事实保真 + 留痕 + 声明）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_ext = sub.add_parser("extract", help="从 .docx 提取纯文本段落，供 LLM 改写")
    p_ext.add_argument("docx", help="原始 .docx 文件")
    p_ext.add_argument("-o", "--output", required=True, help="输出 .txt 路径")

    p_red = sub.add_parser("redline", help="生成经机器自检的 Word 修订稿，并可同步产出留痕与声明")
    p_red.add_argument("--old", required=True, help="改写前 .docx")
    p_red.add_argument("--revised", help="改写后 .docx（推荐）或 .txt（与 --revised-text 二选一）")
    p_red.add_argument("--revised-text", help="直接传入改写后的纯文本字符串")
    p_red.add_argument("-o", "--output", required=True, help="输出的修订稿 .docx 路径")
    p_red.add_argument("--redline-author", default="humanize-mba-text", help="Word 批注框显示的修订作者名")
    p_red.add_argument("--date", help="修订时间戳（ISO8601，默认当前 UTC 时间）")
    p_red.add_argument("--threshold", type=float, default=0.45, help="段落级内联词级 diff 的相似度阈值（默认 0.45）")
    # Revision log / disclosure passthrough
    p_red.add_argument("--log", help="追加写入 revision_log.jsonl 路径")
    p_red.add_argument("--markdown", help="导出 Markdown 留痕报告路径")
    p_red.add_argument("--disclosure-out", help="导出 AI 使用声明草稿路径")
    p_red.add_argument("--template", default="generic_statement", help="声明模板 id")
    p_red.add_argument("--templates", help="自定义声明模板 TOML 路径")
    p_red.add_argument("--model", default="unspecified", help="宿主实际调用的模型名称（如实填写用于声明）")
    p_red.add_argument("--purpose", default="学位论文语言表达润色（减少模板化句式与套话）")
    p_red.add_argument("--section", dest="sections", action="append", help="涉及章节（可多次传入）")
    p_red.add_argument("--school", default="", help="学校全称")
    p_red.add_argument("--author-name", default="", help="论文作者姓名（声明落款）")
    p_red.add_argument("--config", help="扁平 key: value 配置文件（school/author/model）")
    p_red.add_argument("--strict", action="store_true", help="事实锚点校验未通过时返回退出码 1（文件仍会生成供查看，但返回失败码）")

    args = parser.parse_args(argv)

    try:
        if args.command == "extract":
            text = extract_docx_text(args.docx)
            Path(args.output).parent.mkdir(parents=True, exist_ok=True)
            Path(args.output).write_text(text, encoding="utf-8")
            print(f"✅ 已提取 {text.count(chr(10) + chr(10)) + (1 if text else 0)} 个非空段落到: {args.output}")
            print("下一步：让改写者（人或 Agent）另存为 revised.txt，保持原有数字与引用不变，然后运行 redline 子命令。")
            return 0

        if not args.revised and args.revised_text is None:
            print("错误: redline 需要 --revised 或 --revised-text 之一。", file=sys.stderr)
            return 2

        res = generate_redline(
            args.old,
            args.revised,
            args.output,
            revised_text=args.revised_text,
            author=args.redline_author,
            date=args.date,
            threshold=args.threshold,
        )
    except Exception as e:
        print(f"错误: {e}", file=sys.stderr)
        return 2

    print(f"✅ Word 原生修订稿已生成: {res['output']}（修订元素 ins={res['verification']['ins_elements']} / del={res['verification']['del_elements']}）")
    passed_checks = sum(1 for c in res["verification"]["checks"] if c["passed"])
    print(f"✅ docx-trackdiff 机器自检: {passed_checks}/{len(res['verification']['checks'])} 项通过（含接受全部=新稿、拒绝全部=原稿）")

    from scripts.revision_log import process_revision

    rev_res = process_revision(
        res["original_text"],
        res["revised_text"],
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
        input_names={"original": Path(args.old).name, "revised": Path(args.revised).name if args.revised else "<inline-text>"},
        redline_info={
            "path": Path(args.output).name,
            "verified": True,
            "verification_checks": len(res["verification"]["checks"]),
            "ins_elements": res["verification"]["ins_elements"],
            "del_elements": res["verification"]["del_elements"],
            "redline_author": args.redline_author,
            "date": res["date"],
        },
    )
    print("📋 事实锚点校验:", rev_res["fact_check"].summary_text())
    for k, path in rev_res["written"].items():
        print(f"  - {k}: {path}")
    if not rev_res["fact_check"].passed:
        print("⚠️ 检测到数字/引用丢失或新增，请务必先人工核对原稿与改后稿再定稿！")
    return 1 if (args.strict and not rev_res["fact_check"].passed) else 0


if __name__ == "__main__":
    sys.exit(main())
