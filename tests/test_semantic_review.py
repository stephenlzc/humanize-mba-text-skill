"""Tests for the optional LLM semantic-review layer (scripts/semantic_review.py)."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.detect_ai_patterns import AIPatternDetector
from scripts.semantic_review import (
    SEMANTIC_KEYS,
    apply_review,
    build_chat_payload,
    build_review_pack,
    format_semantic_section,
    make_result_template,
    parse_llm_json,
    select_review_units,
    summarize_review,
    validate_review_result,
)

NATURAL = (
    "仓库的盘点差异主要出在两个环节：入库单未及时录入系统，退货件堆在月台超过三天才登记。"
    "我们抽查了2023年10月的126张单据，其中47张缺少复核人签字。"
)
TEMPLATE = (
    "首先，强化顶层设计；其次，健全协同机制；最后，完善保障体系。"
    "通过多维度发力，全面赋能企业战略落地，助力企业高质量发展。"
)
TEXT = "\n\n".join([NATURAL, TEMPLATE, "该车间共有四条装配线。"])


def _filled_review(pack, template_tone=4):
    result = make_result_template(pack)
    result["reviewer"] = {"type": "host_model", "name": "unit-test-model", "notes": ""}
    result["summary"] = {"overall": "medium", "comment": "测试评语"}
    for item in result["items"]:
        item["scores"] = {k: template_tone for k in SEMANTIC_KEYS}
        item["verdict"] = "polish"
        item["reason"] = "测试理由：有模板化表达。"
    return result


class SemanticReviewUnitTest(unittest.TestCase):
    def setUp(self):
        self.det = AIPatternDetector()
        self.report = self.det.generate_report(TEXT)

    def test_select_units_returns_prose_not_tables(self):
        units = select_review_units(self.report, TEXT, top=5)
        self.assertGreaterEqual(len(units), 1)
        for u in units:
            self.assertIn("text", u)
            self.assertNotIn("资料来源", u["text"])
            self.assertNotIn("\n", u["text"].strip())
        # A caption with 资料来源 must never be selected
        report2 = self.det.generate_report("图 1.1 示例图资料来源：某资料。\n\n" + TEXT)
        for u in select_review_units(report2, "图 1.1 示例图资料来源：某资料。\n\n" + TEXT, top=5):
            self.assertNotIn("资料来源", u["text"])

    def test_build_pack_and_template(self):
        pack = build_review_pack(self.report, TEXT, top=5, source_name="sample.txt")
        self.assertEqual(pack["schema_version"], "1.0")
        self.assertIn("template_tone", pack["rubric"])
        self.assertTrue(pack["units"])
        self.assertIn("instructions", pack)
        tpl = make_result_template(pack)
        self.assertEqual(len(tpl["items"]), len(pack["units"]))
        self.assertTrue(all(it["scores"] == {k: None for k in SEMANTIC_KEYS} for it in tpl["items"]))

    def test_validate_and_apply(self):
        pack = build_review_pack(self.report, TEXT, top=5)
        result = _filled_review(pack, template_tone=4)
        validate_review_result(result, pack)
        enriched = apply_review(self.report, result, pack)
        sr = enriched["semantic_review"]
        self.assertEqual(sr["semantic_template_score"], 75.0)  # (4-1)/4*100
        self.assertEqual(sr["semantic_verdict"], "high")
        self.assertEqual(sr["verdict_counts"].get("polish"), len(result["items"]))
        md = format_semantic_section(enriched)
        self.assertIn("语义评审（LLM 主观评分）", md)
        self.assertIn("unit-test-model", md)
        self.assertIn("75.0", md)

    def test_validation_rejects_bad_reviews(self):
        pack = build_review_pack(self.report, TEXT, top=5)
        good = _filled_review(pack)
        bad = json.loads(json.dumps(good)); bad["items"][0]["scores"]["template_tone"] = 9
        with self.assertRaises(ValueError):
            validate_review_result(bad, pack)
        bad2 = json.loads(json.dumps(good)); bad2["items"][0]["verdict"] = "delete"
        with self.assertRaises(ValueError):
            validate_review_result(bad2, pack)
        bad3 = json.loads(json.dumps(good)); bad3["items"][0]["reason"] = ""
        with self.assertRaises(ValueError):
            validate_review_result(bad3, pack)
        bad4 = json.loads(json.dumps(good)); bad4["items"][0]["paragraph_index"] = 99999
        with self.assertRaises(ValueError):
            validate_review_result(bad4, pack)
        with self.assertRaises(ValueError):
            validate_review_result({"items": []}, pack)

    def test_summarize_review_and_verdict(self):
        pack = build_review_pack(self.report, TEXT, top=5)
        result = _filled_review(pack, template_tone=2)
        s = summarize_review(result)
        self.assertEqual(s["semantic_template_score"], 25.0)
        self.assertEqual(s["semantic_verdict"], "low")
        result2 = _filled_review(pack, template_tone=5)
        self.assertEqual(summarize_review(result2)["semantic_verdict"], "high")

    def test_parse_llm_json_handles_fences_and_prose(self):
        self.assertEqual(parse_llm_json('{"a": 1}'), {"a": 1})
        self.assertEqual(parse_llm_json('```json\n{"a": 1}\n```'), {"a": 1})
        self.assertEqual(parse_llm_json('这是结果：\n{"a": 1}\n希望有帮助'), {"a": 1})
        with self.assertRaises(ValueError):
            parse_llm_json("not json")

    def test_build_chat_payload_contains_units(self):
        pack = build_review_pack(self.report, TEXT, top=5)
        payload = build_chat_payload(pack, "some-model")
        self.assertEqual(payload["model"], "some-model")
        self.assertIn("units", payload["messages"][1]["content"])
        self.assertIn("template_tone", payload["messages"][1]["content"])

    def test_cli_prepare_apply_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "in.txt").write_text(TEXT, encoding="utf-8")
            (d / "report.json").write_text(json.dumps(self.report, ensure_ascii=False), encoding="utf-8")
            script = str(ROOT / "scripts" / "semantic_review.py")
            r = subprocess.run(
                [sys.executable, script, "prepare", "--report", "report.json", "--text", "in.txt",
                 "--out", "pack.json", "--result-template", "result.json", "--top", "5"],
                cwd=str(d), capture_output=True, text=True,
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            pack = json.loads((d / "pack.json").read_text(encoding="utf-8"))
            result = json.loads((d / "result.json").read_text(encoding="utf-8"))
            for it in result["items"]:
                it["scores"] = {k: 3 for k in SEMANTIC_KEYS}
                it["verdict"] = "polish"; it["reason"] = "cli test"
            result["reviewer"]["name"] = "cli-model"
            result["summary"]["comment"] = "ok"
            (d / "result.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
            r2 = subprocess.run(
                [sys.executable, script, "apply", "--report", "report.json", "--review", "result.json",
                 "--pack", "pack.json", "--out", "with_sem.json", "--out-md", "final.md"],
                cwd=str(d), capture_output=True, text=True,
            )
            self.assertEqual(r2.returncode, 0, r2.stderr)
            enriched = json.loads((d / "with_sem.json").read_text(encoding="utf-8"))
            self.assertIn("semantic_review", enriched)
            md = (d / "final.md").read_text(encoding="utf-8")
            self.assertIn("语义评审（LLM 主观评分）", md)


if __name__ == "__main__":
    unittest.main()
