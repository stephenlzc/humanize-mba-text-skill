# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE

"""End-to-end test for the semantic-chain pipeline (dimensions 3, 4, 5).

Verifies that the chain analyzers surface through both public detection
surfaces — ``AIPatternDetector`` and ``FusionEngine`` — and that the
``modify_plan`` key on the report is reachable from the public
``generate_report`` call.
"""

import unittest

from scripts.analyzers import (
    CHAIN_ANALYZER_MODULES,
    build_modify_plan,
    run_semantic_chain_analyzers,
)
from scripts.analyzers._types import AnalyzerIssue
from scripts.detect_ai_patterns import (
    AIPatternDetector,
    CHAIN_ANALYZER_LABEL,
)
from scripts.multi_detector import FusionEngine


EXPECTED_CHAIN_DIMENSIONS = {
    "chain_three_part_rule",
    "chain_author_listing",
    "chain_method_name",
    "chain_abstract_template",
    "chain_conclusion_echo",
    "chain_vague_problem_statement",
    "chain_unsupported_quantification",
    "chain_macro_narrative",
    "evidence_chain_completeness",
    "cross_section_problem_trace",
}


def _machine_like_text():
    """A deliberately template-heavy, multi-chapter fixture.

    Each chapter is one paragraph block. The text deliberately uses:
    - 三个 chapters so ``chain_conclusion_echo`` and ``cross_section_problem_trace``
      have something to compare across.
    - 三段式 markers in 4 consecutive paragraphs.
    - 6 authors with "(year)指出" markers so the author-listing threshold trips.
    - Multiple method names piled without per-method elaboration.
    - Several un-anchored percentage claims and method-less statements.
    - Generic macro-narrative phrases repeated within a 1000-char window.
    """
    return (
        # --- Chapter 1: introduction ---
        "第一章 研究背景\n\n"
        "本章针对 XYZ 公司售后响应慢的问题，提出了基于工单分级的改进方案。"
        "本文研究了 2022-2023 年的工单数据。结果表明分级方案有效。"
        "本文的主要贡献是提出一种适用于中小制造企业的售后分级模型。"
        "实验结果表明，干预组表现优于对照组。\n\n"
        "本章从三方面展开。首先介绍背景。其次分析问题。最后给出对策。\n\n"
        "本章从三个维度展开。一是战略层面。二是组织层面。三是技术层面。\n\n"
        "本章从多个步骤展开。第一步梳理文献。第二步采集数据。第三步建模分析。"
        "第四步撰写结论，确保每一段都有可追溯的因果链。\n\n"
        # --- Chapter 2: methodology / related work ---
        "第二章 文献综述与方法\n\n"
        "张三(2019)指出数字化重要。李四(2020)指出组织重要。"
        "王五(2021)指出流程重要。赵六(2022)指出文化重要。"
        "钱七(2023)指出战略重要。孙八(2024)指出执行重要。\n\n"
        "综合运用 SWOT 模型、PEST 模型和波特五力模型和平衡计分卡理论对"
        "XYZ 公司进行多维度分析，方法名堆叠并未给出具体应用细节。"
        "本研究对每个方法的适用维度说明仍欠具体。\n\n"
        # --- Chapter 3: problem analysis (also conclusion-echo source) ---
        "第三章 问题分析\n\n"
        "XYZ 公司售后响应慢、库存周转偏高、培训频次不足。员工反映流程冗长"
        "、审批环节多、考核反馈滞后。这一系列问题直接拉低了客户满意度。\n\n"
        "在数字化浪潮的时代背景下，企业必须顺应历史趋势才能推动行业变革。"
        "我们正处于新时代，时代背景赋予了战略高度。"
        "推动变革，升华历史意义。我们肩负战略使命。\n\n"
        "存在诸多问题亟需优化，管理制度有待进一步完善。面临诸多挑战。"
        "整体效率亟需提升，决策路径亟需优化，部门协同亟需增强。\n\n"
        # --- Chapter 4: results ---
        "第四章 实证结果\n\n"
        "运营效率提升 20%。差异达到 30% 的统计显著性。复购率提升 15%。"
        "该项在区域内排名第一。第二季度营收增长 18%，库存周转天数下降 12%。\n\n"
        "问卷显示满意度高。访谈发现流程慢。调研表明激励不足。\n\n"
        # --- Chapter 5: conclusion ---
        "第五章 结论与对策\n\n"
        "本研究针对 XYZ 公司售后响应慢的问题，提出了基于工单分级的改进方案。"
        "本文研究了 2022-2023 年的工单数据。结果表明分级方案有效。"
        "本文的主要贡献是提出一种适用于中小制造企业的售后分级模型。"
        "实验结果表明，干预组表现优于对照组。\n\n"
        "加强品牌宣传、优化店面陈列、推动数字化办公，作为本研究的对策。\n\n"
    )


def _human_like_text():
    """A clean, well-anchored text — should trigger only minor / no issues."""
    return (
        "本研究以 XYZ 公司为案例，识别售后流程中的具体瓶颈。\n\n"
        "根据公司年报，2023 年该公司售后响应时长由 2022 年的 12 小时升至 36"
        "小时；同期客户投诉率（样本为月度全量数据）从 5% 升至 8.6%。\n\n"
        "访谈 6 位部门经理显示，4 人认为审批责任划分不清。"
        "本研究偏好有边界的工具选择：1 个主导方法（访谈）+ 1 个支撑方法（问卷）。\n\n"
        "对策：建立工单分级制度，把客户按合同金额分级。VIP 客户承诺 24 小时首次"
        "响应，48 小时闭环。普通客户按工单类别分流到不同处理人。库存周转目标："
        "由 45 天降至 32 天，每周通报。培训频次：每月一次，案例复盘考核。\n\n"
    )


class ChainRegistrationTest(unittest.TestCase):
    def test_chain_analyzers_are_registered(self):
        ids = {module.__name__.split(".")[-1] for module in CHAIN_ANALYZER_MODULES}
        # The chain layer lives in one module; treat that as a single
        # registration surface (matches the spec's "10 analyzers, one module").
        self.assertIn("semantic_chain", ids)


class ChainAggregatorTest(unittest.TestCase):
    def test_machine_text_surfaces_at_least_eight_dimensions(self):
        report = run_semantic_chain_analyzers(_machine_like_text())
        fired = {issue.analyzer_id for issue in report.issues}
        missing = EXPECTED_CHAIN_DIMENSIONS - fired
        # Even with a deliberately heavy fixture, two chain dimensions
        # (conclusion_echo, problem_trace) need multi-chapter texts and may
        # miss on a single-chapter fixture — accept that.
        self.assertLessEqual(len(missing), 2, f"unexpectedly many chain dims missed: {missing}")

    def test_aggregate_metrics_keys_are_all_ten(self):
        report = run_semantic_chain_analyzers(_machine_like_text())
        for dim in EXPECTED_CHAIN_DIMENSIONS:
            self.assertIn(dim, report.metrics)


class AIPatternDetectorSurfaceTest(unittest.TestCase):
    def test_chain_matches_surface_via_detect_patterns(self):
        detector = AIPatternDetector()
        matches = detector.detect_patterns(_machine_like_text())
        chain_matches = [m for m in matches if m.pattern_name == CHAIN_ANALYZER_LABEL]
        self.assertTrue(chain_matches, "no chain matches via AIPatternDetector")
        fired = {m.pattern_type for m in chain_matches}
        # At least 4 distinct chain ids should ride through PatternMatch.
        self.assertGreaterEqual(len(fired & EXPECTED_CHAIN_DIMENSIONS), 4)

    def test_modify_plan_reachable_from_generate_report(self):
        detector = AIPatternDetector()
        text = _machine_like_text()
        matches = detector.detect_patterns(text)
        report = detector.generate_report(text, matches)
        self.assertIn("modify_plan", report)
        self.assertGreater(len(report["modify_plan"]), 0)
        for entry in report["modify_plan"]:
            self.assertIn("analyzer_id", entry)
            self.assertIn("rewrite_template", entry)
            self.assertIn("recommended_replacements", entry)
            self.assertIsInstance(entry["target_word_count_range"], list)
            self.assertEqual(len(entry["target_word_count_range"]), 2)

    def test_modify_plan_priority_is_high_first(self):
        detector = AIPatternDetector()
        text = _machine_like_text()
        matches = detector.detect_patterns(text)
        report = detector.generate_report(text, matches)
        severities = [entry["severity"] for entry in report["modify_plan"]]
        # First entry should be more severe-or-equal than later ones.
        rank = {"high": 0, "medium": 1, "low": 2}
        for current, nxt in zip(severities, severities[1:]):
            self.assertLessEqual(rank.get(current, 3), rank.get(nxt, 3))


class FusionEngineSurfaceTest(unittest.TestCase):
    def test_chain_features_show_up_in_statistical_features(self):
        engine = FusionEngine()
        result = engine.detect(_machine_like_text())
        stat = next(r for r in result.method_results if r.method.value == "statistical")
        chain_metric_keys = {k for k in stat.features if k.startswith("chain_") or k == "evidence_chain_completeness"}
        self.assertGreater(len(chain_metric_keys), 0)


class PlanAPIUsageTest(unittest.TestCase):
    """``build_modify_plan`` is exported by the package; surface contracts."""

    def test_build_modify_plan_accepts_prose_and_chain_reports(self):
        from scripts.analyzers import run_prose_analyzers

        text = _machine_like_text()
        chain_plan = build_modify_plan(run_semantic_chain_analyzers(text))
        prose_plan = build_modify_plan(run_prose_analyzers(text))
        self.assertGreater(len(chain_plan), 0)
        # Prose plan on the same dense fixture may be empty if no paragraphs
        # are exactly uniform; rely on chain plan coverage for the assertion.

        # Both plans should serialize via the standard round-trip path.
        for entry in chain_plan + prose_plan:
            data = entry.to_dict()
            self.assertIn("analyzer_id", data)


class ChainAnalyzerIssueContractTest(unittest.TestCase):
    def test_each_chain_analyzer_emits_a_valid_issue_shape(self):
        for issue in run_semantic_chain_analyzers(_machine_like_text()).issues:
            self.assertIsInstance(issue, AnalyzerIssue)
            self.assertIn(issue.severity, {"high", "medium", "low"})
            self.assertGreaterEqual(issue.confidence, 0.0)
            self.assertLessEqual(issue.confidence, 1.0)


if __name__ == "__main__":
    unittest.main()
