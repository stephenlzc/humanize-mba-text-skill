# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE

"""Unit tests for scripts/revision_log.py."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.revision_log import (
    load_revision_log,
    process_revision,
    render_revision_log_markdown,
)


BEFORE = "根据2023年统计，A公司客户投诉率为8.6%，样本量N=120，结果未通过显著性检验。"
AFTER_OK = "2023年的统计（N=120）显示，A公司客户投诉率为8.6%，但这一差异未通过显著性检验。"
AFTER_BAD = "统计显示A公司客户投诉率只有5%，效果显著。"


class RevisionLogTest(unittest.TestCase):
    def test_process_revision_appends_and_renders(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            log = d / "logs" / "revision_log.jsonl"
            md = d / "logs" / "留痕.md"
            disc = d / "logs" / "声明.md"

            r1 = process_revision(
                BEFORE, AFTER_OK,
                model="test-model-a", sections=["第3章"], log_path=log,
                markdown_path=md, disclosure_out=disc, school="测试大学",
            )
            self.assertTrue(r1["fact_check"].passed)
            r2 = process_revision(
                BEFORE, AFTER_BAD,
                model="test-model-a", sections=["第3章"], log_path=log,
                markdown_path=md,
            )
            self.assertFalse(r2["fact_check"].passed)

            rows = load_revision_log(log)
            self.assertEqual(len(rows), 2, "second call must append, not overwrite")
            self.assertNotEqual(rows[0]["entry_id"], rows[1]["entry_id"])
            self.assertEqual(len(rows[0]["hashes"]["original_sha256"]), 64)
            self.assertEqual(rows[0]["hashes"]["original_sha256"], rows[1]["hashes"]["original_sha256"])

            md_text = md.read_text(encoding="utf-8")
            self.assertIn("需要人工重点复核的记录明细", md_text)
            self.assertIn("❌ 未通过", md_text)
            # Disclosure built from r1 (only 1 passing entry in log at that moment)
            disc_text = disc.read_text(encoding="utf-8")
            self.assertIn("test-model-a", disc_text)
            self.assertIn("测试大学", disc_text)

    def test_corrupted_jsonl_raises_clear_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.jsonl"
            bad.write_text('{"ok": 1}\n{not json}\n', encoding="utf-8")
            with self.assertRaises(ValueError):
                load_revision_log(bad)

    def test_cli_from_log_and_strict(self):
        script = str(ROOT / "scripts" / "revision_log.py")
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "b.txt").write_text(BEFORE, encoding="utf-8")
            (d / "ok.txt").write_text(AFTER_OK, encoding="utf-8")
            (d / "bad.txt").write_text(AFTER_BAD, encoding="utf-8")
            log = d / "revision_log.jsonl"

            ok_run = subprocess.run([
                sys.executable, script, "-o", str(d / "b.txt"), "-r", str(d / "ok.txt"),
                "--log", str(log), "--strict", "--model", "m1",
            ], capture_output=True, text=True)
            self.assertEqual(ok_run.returncode, 0, ok_run.stderr)

            bad_run = subprocess.run([
                sys.executable, script, "-o", str(d / "b.txt"), "-r", str(d / "bad.txt"),
                "--log", str(log), "--strict",
            ], capture_output=True, text=True)
            self.assertEqual(bad_run.returncode, 1)
            self.assertEqual(len(load_revision_log(log)), 2)

            out_md = d / "summary.md"
            from_run = subprocess.run([
                sys.executable, script, "--from-log", str(log), "--markdown", str(out_md),
            ], capture_output=True, text=True)
            self.assertEqual(from_run.returncode, 0, from_run.stderr)
            self.assertIn("| 2 |", out_md.read_text(encoding="utf-8"))

            render_only = render_revision_log_markdown([])
            self.assertIn("修改记录总表", render_only)


if __name__ == "__main__":
    unittest.main()
