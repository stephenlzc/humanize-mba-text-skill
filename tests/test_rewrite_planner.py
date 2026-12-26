# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE

"""Unit tests for ``rewrite_planner.build_modify_plan``.

The planner is supposed to turn a list of ``AnalyzerIssue`` objects into a
structured modify plan — one ``ModifyEntry`` per issue, sorted by severity then
location. Each entry must carry the location, suggestion, an actionable
template, recommended replacements, and a word-count range. The plan must
also remain JSON-serializable end-to-end since it lives on the public report.
"""

import json
import unittest

from scripts.analyzers import (
    build_modify_plan,
    merge_plans,
    run_prose_analyzers,
    run_semantic_chain_analyzers,
)
from scripts.analyzers._types import AnalyzerIssue, AnalyzerReport
from scripts.analyzers.rewrite_planner import ModifyEntry


def _make_issue(analyzer_id, severity, location="global"):
    return AnalyzerIssue(
        analyzer_id=analyzer_id,
        severity=severity,
        confidence=0.5,
        location=location,
        evidence="fixture",
        suggestion="改写方向",
    )


class BasicPlanTest(unittest.TestCase):
    def test_single_issue_produces_one_entry(self):
        plan = build_modify_plan([_make_issue("chain_three_part_rule", "high")])
        self.assertEqual(len(plan), 1)
        entry = plan[0]
        self.assertIsInstance(entry, ModifyEntry)
        self.assertEqual(entry.analyzer_id, "chain_three_part_rule")
        self.assertEqual(entry.severity, "high")
        self.assertEqual(entry.location, "global")

    def test_plan_sorted_high_to_low(self):
        issues = [
            _make_issue("chain_macro_narrative", "low"),
            _make_issue("chain_unsupported_quantification", "high"),
            _make_issue("chain_vague_problem_statement", "medium"),
        ]
        plan = build_modify_plan(issues)
        severities = [entry.severity for entry in plan]
        self.assertEqual(severities, ["high", "medium", "low"])


class SkeletonContentTest(unittest.TestCase):
    def test_chain_analyzer_gets_targeted_template(self):
        plan = build_modify_plan([_make_issue("chain_three_part_rule", "high")])
        entry = plan[0]
        self.assertIn("对比", entry.rewrite_template)  # one of the three alternatives listed
        self.assertIn("案例", entry.rewrite_template)
        self.assertIn("因果", entry.rewrite_template)
        self.assertGreater(len(entry.recommended_replacements), 0)
        # Word-count range is preserved as a 2-tuple on the dataclass.
        self.assertEqual(len(entry.target_word_count_range), 2)
        self.assertLessEqual(entry.target_word_count_range[0], entry.target_word_count_range[1])

    def test_unknown_analyzer_falls_back_to_default_skeleton(self):
        plan = build_modify_plan([_make_issue("nonexistent_analyzer_id", "high")])
        entry = plan[0]
        self.assertIn("改写", entry.rewrite_template)
        self.assertGreater(len(entry.recommended_replacements), 0)


class SerializationTest(unittest.TestCase):
    def test_plan_is_json_serializable(self):
        issues = [
            _make_issue("chain_three_part_rule", "high"),
            _make_issue("chain_macro_narrative", "medium"),
            _make_issue("uniform_sentence_length", "low"),
        ]
        plan = build_modify_plan(issues)
        encoded = json.dumps([entry.to_dict() for entry in plan], ensure_ascii=False)
        decoded = json.loads(encoded)
        self.assertEqual(len(decoded), 3)
        for entry in decoded:
            self.assertIn("analyzer_id", entry)
            self.assertIn("rewrite_template", entry)
            self.assertIn("target_word_count_range", entry)
            # tuple/list shape must survive serialisation
            self.assertIsInstance(entry["target_word_count_range"], list)
            self.assertEqual(len(entry["target_word_count_range"]), 2)


class ReportInputTest(unittest.TestCase):
    def test_plan_accepts_analyzer_report_input(self):
        report = AnalyzerReport(
            issues=[_make_issue("chain_unsupported_quantification", "high")]
        )
        plan = build_modify_plan(report)
        self.assertEqual(len(plan), 1)

    def test_empty_input_returns_empty_plan(self):
        self.assertEqual(build_modify_plan([]), [])
        self.assertEqual(build_modify_plan(AnalyzerReport()), [])


class MergePlansTest(unittest.TestCase):
    def test_merge_concatenates_then_sorts(self):
        prose_report = AnalyzerReport(
            issues=[_make_issue("uniform_sentence_length", "low")],
        )
        chain_report = AnalyzerReport(
            issues=[_make_issue("chain_unsupported_quantification", "high")],
        )
        plan = merge_plans([prose_report, chain_report])
        self.assertEqual(len(plan), 2)
        self.assertEqual(plan[0].severity, "high")
        self.assertEqual(plan[1].severity, "low")


class LivePipelineTest(unittest.TestCase):
    """End-to-end check: prose + chain analyzers feed straight into the planner."""

    # Use the dense machine-style fixture already proven to fire most chain
    # dimensions in test_analyzer_semantic_chain.ChainAggregatorTest.
    FIXTURE = (
        "本章针对 XYZ 公司问题展开。首先介绍背景。其次分析问题。最后给出对策。\n\n"
        "本章从三个维度展开。一是战略层面。二是组织层面。三是技术层面。\n\n"
        "张三(2019)指出数字化重要。李四(2020)指出组织重要。"
        "王五(2021)指出流程重要。赵六(2022)指出文化重要。"
        "钱七(2023)指出战略重要。孙八(2024)指出执行重要。\n\n"
        "综合运用 SWOT 模型、PEST 模型和波特五力模型进行多维度分析。"
        "方法名堆叠并未给出每个方法的具体应用。\n\n"
        "本文针对 ABC 问题提出方案。本文研究了 2023 年数据。"
        "结果表明改进有效。本文的主要贡献是提出一种方法。\n\n"
        "在数字化浪潮的时代背景下，企业必须顺应历史趋势才能推动行业变革。"
        "战略高度赋予我们使命感，时代背景赋予企业责任。\n\n"
        "存在诸多问题亟需优化，管理制度有待进一步完善。面临诸多挑战，亟需改进。"
        "整体效率亟需提升，决策路径亟需优化。\n\n"
        "运营效率提升 20%。差异达到 30% 的统计显著性。复购率提升 15%。"
        "该项在区域内排名第一。第二季度营收增长 18%。\n\n"
        "问卷显示满意度高。访谈发现流程慢。调研表明激励不足。\n\n"
        "本段所有结论均基于上述定性观察，缺乏来源说明。\n\n"
    )

    def test_combined_pipeline_yields_actionable_plan(self):
        prose_report = run_prose_analyzers(self.FIXTURE)
        chain_report = run_semantic_chain_analyzers(self.FIXTURE)
        plan = merge_plans([prose_report, chain_report])
        self.assertGreater(len(plan), 0)
        ids = [entry.analyzer_id for entry in plan]
        # At least one chain id should surface; at least one prose id too.
        self.assertTrue(
            any(i.startswith("chain_") or i.startswith("evidence_") or i == "cross_section_problem_trace"
                for i in ids),
            f"no chain id in plan: {ids}",
        )
        self.assertTrue(
            any(i in {
                "uniform_sentence_length",
                "uniform_paragraph_length",
                "paragraph_edge_template_repeat",
                "paragraph_structure_uniformity",
                "chapter_template_repeat",
            } for i in ids),
            f"no prose id in plan: {ids}",
        )


if __name__ == "__main__":
    unittest.main()
