# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE

"""Unit tests for scripts/ai_disclosure.py."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.ai_disclosure import (
    load_templates,
    read_flat_kv_config,
    render_disclosure,
)


def _sample_log(passed=True):
    return [
        {
            "date": "2026-12-01",
            "model": "kimi-k3.2-flash",
            "sections": ["第3章 现状分析"],
            "metrics": {"original_chars": 1200, "revised_chars": 1100, "change_ratio": 0.22},
            "fact_check": {
                "passed": passed,
                "anchor_stats": {"preservation_rate": 1.0 if passed else 0.8},
            },
            "redline_docx": {"path": "tracked.docx", "verified": True},
        },
        {
            "date": "2026-12-03",
            "model": "kimi-k3.2-flash",
            "sections": ["第4章 对策建议"],
            "metrics": {"original_chars": 800, "revised_chars": 750, "change_ratio": 0.15},
            "fact_check": {
                "passed": True,
                "anchor_stats": {"preservation_rate": 1.0},
            },
        },
    ]


class AIDisclosureTest(unittest.TestCase):
    def test_all_statement_templates_render_cleanly(self):
        data = load_templates()["templates"]
        self.assertGreaterEqual(len(data), 4)
        for tid in ("generic_statement", "footnote", "declaration_page"):
            text = render_disclosure(
                tid,
                school="测试大学",
                author_name="张三",
                model="test-model-x",
                sections=["第3章"],
                date="2026-12-26",
                log_entries=_sample_log(True),
            )
            # No unresolved $placeholders left behind
            self.assertNotRegex(text, r"\$[a-z_]+")
            for needle in ("humanize-mba-text", "test-model-x", "第3章"):
                if tid == "footnote":
                    self.assertIn("humanize-mba-text", text)
                else:
                    self.assertIn(needle, text)
            self.assertIn("测试大学", text) if tid != "footnote" else None

    def test_log_aggregation_and_failed_check_warning(self):
        good_text = render_disclosure("generic_statement", log_entries=_sample_log(True), model="")
        self.assertIn("2026-12-01 至 2026-12-03", good_text)
        self.assertIn("kimi-k3.2-flash", good_text)
        self.assertIn("全部通过", good_text)
        self.assertIn("Word 修订稿", good_text)

        entries = _sample_log(True)
        entries[0]["fact_check"]["passed"] = False
        bad_text = render_disclosure("generic_statement", log_entries=entries)
        self.assertIn("未通过", bad_text)
        self.assertIn("⚠️", bad_text)

    def test_unused_template_warns_against_false_declaration(self):
        text = render_disclosure("unused_statement")
        self.assertIn("确实未", text)
        self.assertIn("⚠️", text)

    def test_unknown_template_raises(self):
        with self.assertRaises(ValueError):
            render_disclosure("nonexistent_template_xyz")

    def test_read_flat_kv_config_yaml_and_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            yml = d / "school-format.yaml"
            yml.write_text(
                "# comment\nschool: \"测试大学\"\nauthor: 张三\n  nested_key: 不应读取\nmodel: kimi-x\nempty: {}\n",
                encoding="utf-8",
            )
            cfg = read_flat_kv_config(yml)
            self.assertEqual(cfg.get("school"), "测试大学")
            self.assertEqual(cfg.get("author"), "张三")
            self.assertEqual(cfg.get("model"), "kimi-x")
            self.assertNotIn("nested_key", cfg)

            js = d / "cfg.json"
            js.write_text(json.dumps({"school_name": "另一所大学", "author": "李四"}), encoding="utf-8")
            cj = read_flat_kv_config(js)
            self.assertEqual(cj["school_name"], "另一所大学")

    def test_cli_list_and_generate_from_log(self):
        script = str(ROOT / "scripts" / "ai_disclosure.py")
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            log_path = d / "log.jsonl"
            log_path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in _sample_log(True)), encoding="utf-8")
            out = d / "out.md"
            r = subprocess.run(
                [sys.executable, script, "--list-templates"], capture_output=True, text=True
            )
            self.assertEqual(r.returncode, 0)
            self.assertIn("generic_statement", r.stdout)

            r2 = subprocess.run(
                [
                    sys.executable, script, "--template", "generic_statement",
                    "--log", str(log_path), "--school", "示例大学", "-o", str(out),
                ],
                capture_output=True, text=True,
            )
            self.assertEqual(r2.returncode, 0, r2.stderr)
            self.assertIn("示例大学", out.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
