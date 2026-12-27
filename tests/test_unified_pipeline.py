# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE

"""v2.0 unified pipeline contract tests.

Covers the failure modes found in v1.5:
- direct script invocation crashing with ModuleNotFoundError outside repo root;
- feedback_generator silently reporting 0.0% / 0 issues when fed report.json or plan.json;
- --apply overwriting non-.txt input files or executing arbitrary regex from JSON;
- modify_plan only containing analyzer issues (so "clear modify_plan" was unsound);
- line_number hardcoded to 0 for analyzer matches;
- TOML files being parsed repeatedly within one report run.
"""

import json
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "scripts"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

AI_TEXT = (
    "随着数字化转型的不断深入，企业面临着前所未有的机遇与挑战。因此，企业需要加强内部管理，提升核心竞争力。\n"
    "一方面，要优化组织结构；另一方面，要完善激励机制。综上所述，本文通过深入分析，提出了一系列切实可行的对策建议。\n"
    "值得注意的是，相关研究表明，赋能抓手闭环能够显著提升组织韧性。据统计，A公司2023年员工满意度提升了35.7%。\n"
)

HUMAN_TEXT = (
    "A公司仓库的盘点差异主要出在两个环节：一是入库单未及时录入系统，二是退货件堆在月台超过三天才登记。\n"
    "我们抽查了2023年10月至12月的126张单据，其中47张缺少复核人签字。仓库主管解释，旺季临时工流动大，交接时只看箱数不看批次。\n"
    "这说明问题不在员工态度，而在交接流程本身缺少硬性核对节点。\n"
)


def _run_cli(script_name: str, *args, cwd: Path, expected_rc: int = 0):
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS / script_name), *[str(a) for a in args]],
        cwd=str(cwd),
        capture_output=True,
        text=True,
    )
    if proc.returncode != expected_rc:
        raise AssertionError(
            f"{script_name} {args} exited {proc.returncode}, expected {expected_rc}\n"
            f"stdout: {proc.stdout[:600]}\nstderr: {proc.stderr[:600]}"
        )
    return proc


class UnifiedPipelineContractTest(unittest.TestCase):
    def test_direct_script_calls_from_clean_cwd(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "input.txt").write_text(AI_TEXT, encoding="utf-8")
            _run_cli("multi_detector.py", "input.txt", "-o", "multi.md", cwd=d)
            self.assertTrue((d / "multi.md").read_text(encoding="utf-8").startswith("# AI 写作特征检测报告"))

            _run_cli("detect_ai_patterns.py", "input.txt", "-o", "report.json", cwd=d)
            report = json.loads((d / "report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["schema_version"], "2.1")
            self.assertGreater(report["summary"]["total_issues"], 0)
            self.assertTrue(all(m["line_number"] >= 1 for m in report["matches"]))

            # stdout must remain pure JSON without trailing summary noise
            proc = _run_cli("multi_detector.py", "input.txt", "-f", "json", cwd=d)
            json.loads(proc.stdout)
            proc = _run_cli("detect_ai_patterns.py", "input.txt", cwd=d)
            json.loads(proc.stdout)

    def test_feedback_never_silently_zero_on_supported_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "input.txt").write_text(AI_TEXT, encoding="utf-8")
            _run_cli("detect_ai_patterns.py", "input.txt", "-o", "report.json", cwd=d)
            _run_cli("multi_detector.py", "input.txt", "-f", "json", "-o", "det.json", "--plan", "plan.json", cwd=d)

            for src in ("report.json", "det.json", "plan.json"):
                out = f"fb_{src}.md"
                _run_cli("feedback_generator.py", src, "--text", "input.txt", "-o", out, cwd=d)
                content = (d / out).read_text(encoding="utf-8")
                self.assertNotIn("发现问题数**: 0", content, f"unexpected zero issues from {src}")

            # JSON output actually produces valid JSON
            _run_cli("feedback_generator.py", "report.json", "-f", "json", "-o", "fb.json", cwd=d)
            parsed = json.loads((d / "fb.json").read_text(encoding="utf-8"))
            self.assertGreater(parsed["summary"]["total_issues"], 0)

    def test_feedback_rejects_unknown_json_shape(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "bad.json").write_text("{}", encoding="utf-8")
            (d / "in.txt").write_text(AI_TEXT, encoding="utf-8")
            _run_cli(
                "feedback_generator.py", "bad.json", "--text", "in.txt", "-o", "should_not_exist.md",
                cwd=d, expected_rc=2,
            )
            self.assertFalse((d / "should_not_exist.md").exists())

    def test_apply_is_whitelist_only_and_never_overwrites_md(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            original = "在 SWOT 分析 中，数据见 2023 年报表。   \n\n\n\n第二段保持原样。\n"
            (d / "draft.md").write_text(original, encoding="utf-8")
            # Malicious/buggy JSON trying to delete words via arbitrary pattern must be ignored.
            evil = {
                "matches": [
                    {"pattern_type": "mixed_spacing", "line_number": 1, "content": "SWOT", "suggestion": "", "severity": "high", "weight": 0.5},
                ],
                "modifications": [
                    {"issue_type": "ai_buzzwords", "pattern": "[\u4e00-\u9fff]+", "replacement": "被篡改", "auto_fixable": True}
                ],
            }
            (d / "evil.json").write_text(json.dumps(evil), encoding="utf-8")
            _run_cli("feedback_generator.py", "evil.json", "--text", "draft.md", "--apply", cwd=d)
            self.assertEqual((d / "draft.md").read_text(encoding="utf-8"), original)
            fixed = (d / "draft_fixed.txt").read_text(encoding="utf-8")
            self.assertNotIn("被篡改", fixed)
            self.assertIn("在SWOT", fixed)
            self.assertIn("第二段保持原样", fixed)

    def test_modify_plan_and_score_invariants(self):
        from scripts.detect_ai_patterns import AIPatternDetector

        det = AIPatternDetector()
        rep_ai = det.generate_report(AI_TEXT)
        rep_hu = det.generate_report(HUMAN_TEXT)
        self.assertEqual(bool(rep_ai["modify_plan"]), bool(rep_ai["matches"]))
        self.assertEqual(bool(rep_hu["modify_plan"]), bool(rep_hu["matches"]))
        self.assertLess(rep_hu["summary"]["ai_score"], rep_ai["summary"]["ai_score"])
        self.assertGreater(rep_hu["summary"]["ai_score"], -1)  # non-negative heuristic

    def test_toml_files_are_cached_per_process(self):
        calls = []
        orig_load = tomllib.load

        def counting_load(fp):
            calls.append(getattr(fp, "name", str(fp)))
            return orig_load(fp)

        import scripts.rule_loader as rl

        rl._read_toml_cached.cache_clear()
        rl.tomllib.load = counting_load
        try:
            from scripts.detect_ai_patterns import AIPatternDetector

            det = AIPatternDetector()
            det.generate_report(AI_TEXT)
            det.generate_report(HUMAN_TEXT)
        finally:
            rl.tomllib.load = orig_load
            rl._read_toml_cached.cache_clear()
        # Only ~8 rule TOML files exist; with caching even repeated calls stay well below 30.
        self.assertLess(len(calls), 30, f"TOML was re-parsed from disk too often: {len(calls)}")


if __name__ == "__main__":
    unittest.main()
