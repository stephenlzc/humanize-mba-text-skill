# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE

"""Integration tests for integrated docx-trackdiff engine (scripts/docx_redline.py).

Skips cleanly when lxml is not installed (core text tools remain zero-dependency).
CI installs lxml and runs these end-to-end checks, including real image bytes.
"""

import base64
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.docx_redline import extract_docx_text, text_to_docx

try:
    import lxml  # noqa: F401
    HAS_LXML = True
except ImportError:
    HAS_LXML = False


OLD_TEXT = (
    "第3章 渠道问题分析\n\n"
    "随着市场变化加快，A公司需要加强管理。公司2023年经销商有240家，销售额1.2亿元。\n\n"
    "张三(2020)指出渠道冲突影响效率[12]，见表3-1。"
)
NEW_TEXT = (
    "第3章 渠道问题分析\n\n"
    "A公司渠道压力主要来自经销商周转放缓。2023年公司共有240家经销商，渠道销售额1.2亿元。\n\n"
    "张三(2020)与表3-1的数据均指向渠道冲突问题[12]。"
)
RED_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO7Z0ioAAAAASUVORK5CYII="
)


def _docx_with_image(text: str, out_path: Path, caption: str) -> Path:
    """Build a .docx containing one inline image paragraph before the caption."""
    text_to_docx(text, out_path)
    with zipfile.ZipFile(out_path) as zf:
        parts = {n: zf.read(n) for n in zf.namelist()}
    doc_xml = parts["word/document.xml"].decode("utf-8")
    drawing = (
        '<w:p><w:r><w:drawing><wp:inline xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing">'
        '<wp:extent cx="100000" cy="100000"/>'
        '<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
        '<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">'
        '<pic:nvPicPr><pic:cNvPr id="1" name="p.png"/><pic:cNvPicPr/></pic:nvPicPr>'
        '<pic:blipFill><a:blip r:embed="rIdImg1" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"/>'
        '<a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
        '<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="100000" cy="100000"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>'
        "</pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>"
    )
    assert "<w:sectPr>" in doc_xml
    # Append a standalone image paragraph before sectPr; NEW_TEXT omits it so it is deleted.
    doc_xml = doc_xml.replace("<w:sectPr>", drawing + "<w:sectPr>")
    parts["word/document.xml"] = doc_xml.encode("utf-8")
    parts["word/media/image1.png"] = RED_PNG
    parts["word/_rels/document.xml.rels"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rIdImg1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/image1.png"/>'
        "</Relationships>"
    ).encode("utf-8")
    parts["[Content_Types].xml"] = parts["[Content_Types].xml"].decode("utf-8").replace(
        "</Types>", '<Default Extension="png" ContentType="image/png"/></Types>'
    ).encode("utf-8")
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for k, v in parts.items():
            zf.writestr(k, v)
    return out_path


@unittest.skipUnless(HAS_LXML, "lxml not installed (install with: pip install lxml)")
class DocxRedlineIntegrationTest(unittest.TestCase):
    def test_text_docx_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = text_to_docx(OLD_TEXT, Path(tmp) / "old.docx")
            self.assertEqual(extract_docx_text(p), OLD_TEXT)

    def test_redline_from_txt_and_docx_and_all_checks(self):
        from scripts.docx_redline import generate_redline

        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            old_docx = text_to_docx(OLD_TEXT, d / "old.docx")
            new_docx = text_to_docx(NEW_TEXT, d / "new.docx")
            rev_txt = d / "new.txt"
            rev_txt.write_text(NEW_TEXT, encoding="utf-8")

            for label, rev in (("txt", rev_txt), ("docx", new_docx)):
                out = d / f"tracked_{label}.docx"
                res = generate_redline(old_docx, rev, out)
                self.assertTrue(res["verified"])
                self.assertEqual(len(res["verification"]["checks"]), 7)
                self.assertTrue(all(c["passed"] for c in res["verification"]["checks"]))
                self.assertTrue(out.is_file())
                with zipfile.ZipFile(out) as zf:
                    xml = zf.read("word/document.xml").decode("utf-8")
                    settings = zf.read("word/settings.xml").decode("utf-8")
                self.assertIn("trackChanges", settings)

    def test_image_bytes_preserved_when_image_paragraph_removed(self):
        from scripts.docx_redline import generate_redline

        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            old_with_img = _docx_with_image(OLD_TEXT, d / "old_img.docx", "见表3-1。")
            new_docx = text_to_docx(NEW_TEXT.replace("，见表3-1", ""), d / "new_no_img.docx")
            res = generate_redline(old_with_img, new_docx, d / "redline_img.docx")
            self.assertTrue(res["verified"], res["verification"])
            names = [c["name"] for c in res["verification"]["checks"]]
            self.assertTrue(any("image bytes preserved" in n for n in names))
            with zipfile.ZipFile(d / "redline_img.docx") as zf:
                media = [n for n in zf.namelist() if n.startswith("word/media/")]
                self.assertTrue(any(zf.read(m) == RED_PNG for m in media))

    def test_cli_end_to_end_with_log_disclosure_and_strict(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            old_docx = text_to_docx(OLD_TEXT, d / "draft.docx")
            rev_txt = d / "rev.txt"
            rev_txt.write_text(NEW_TEXT, encoding="utf-8")
            out = d / "tracked.docx"
            log = d / "revision_log.jsonl"
            md = d / "trace.md"
            disc = d / "disc.md"

            script = str(ROOT / "scripts" / "docx_redline.py")
            r = subprocess.run(
                [
                    sys.executable, script, "redline", "--old", str(old_docx), "--revised", str(rev_txt),
                    "-o", str(out), "--log", str(log), "--markdown", str(md), "--disclosure-out", str(disc),
                    "--model", "unit-test-model", "--school", "测试大学", "--strict",
                ],
                cwd=str(d),  # ensure works from outside repo root
                capture_output=True, text=True,
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertTrue(out.is_file() and log.is_file() and md.is_file() and disc.is_file())

            # Now corrupt a number -> redline itself is still machine-verified, but --strict exits 1
            bad_txt = d / "bad.txt"
            bad_txt.write_text(NEW_TEXT.replace("1.2亿元", "9.9亿元"), encoding="utf-8")
            bad_out = d / "tracked_bad.docx"
            r2 = subprocess.run(
                [
                    sys.executable, script, "redline", "--old", str(old_docx), "--revised", str(bad_txt),
                    "-o", str(bad_out), "--strict",
                ],
                capture_output=True, text=True,
            )
            self.assertEqual(r2.returncode, 1)
            self.assertTrue(bad_out.is_file(), "redline faithfully tracks the bad revision, fact gate reports exit 1")

            # extract subcommand works from any cwd
            ext_txt = d / "ext.txt"
            r3 = subprocess.run([sys.executable, script, "extract", str(old_docx), "-o", str(ext_txt)], cwd=str(d), capture_output=True, text=True)
            self.assertEqual(r3.returncode, 0, r3.stderr)
            self.assertEqual(ext_txt.read_text(encoding="utf-8"), OLD_TEXT)


if __name__ == "__main__":
    unittest.main()
