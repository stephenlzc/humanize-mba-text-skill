"""Contract tests: a rewrite request must deliver rewritten text, not just a report."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class RewriteDeliverableContractTest(unittest.TestCase):
    def test_skill_md_requires_rewritten_output_not_only_report(self):
        text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("默认交付：改写任务必须直接交出改写后的正文", text)
        self.assertIn("只做检测 / 只列建议 = 任务没完成", text)
        self.assertIn("只清理空格等机械格式", text)
        self.assertIn("真正的「改说法」由你（宿主 Agent）", text)
        # A workflow with actual rewrite/deliver/fact-check steps
        for phrase in ("你逐句改写", "fact_guard.py --original", "modify_plan` 清空或明显减少"):
            self.assertIn(phrase, text)

    def test_readme_explains_scripts_only_detect_and_agent_rewrites(self):
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("让 Agent 直接帮你改写（推荐用法）", text)
        self.assertIn("Python 脚本只做检测定位，不会自动改写句式", text)
        self.assertIn("只交检测报告不算完成任务", text)

    def test_apply_cli_prints_it_does_not_rewrite_sentences(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "in.txt").write_text("至 2022 年，企业 需要 加强 管理。", encoding="utf-8")
            (d / "report.json").write_text(
                '{"matches":[{"pattern_type":"mixed_spacing","line_number":1,"content":"至 2022",'
                '"suggestion":"","severity":"medium","weight":0.8,"char_start":0,"char_end":5}]}',
                encoding="utf-8",
            )
            proc = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "feedback_generator.py"), "report.json",
                 "--text", "in.txt", "--apply"],
                cwd=str(d), capture_output=True, text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("只清理空格等机械格式，不会改写句式", proc.stdout)
            self.assertIn("逐句改写", proc.stdout)
            self.assertTrue((d / "in_fixed.txt").is_file())


if __name__ == "__main__":
    unittest.main()
