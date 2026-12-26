# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE

"""Unit tests for the 10 semantic-chain analyzers (dimensions 3, 4, 5).

Each analyzer must:
- stay silent on text below the minimum sample guard (~200 chars)
- fire on a deliberately template-heavy fixture (≥ 200 chars per call)
- report a confidence / severity that matches the design (high → medium → low)

Every machine fixture here uses enough filler to clear ``is_short_text`` while
still keeping the targeted pattern at the front.
"""

import unittest

from scripts.analyzers import semantic_chain


def _ids(report) -> set:
    return {issue.analyzer_id for issue in report.issues}


class ShortTextGuardTest(unittest.TestCase):
    """Every chain analyzer must stay silent on tiny text (no spurious hits)."""

    SHORT = "对策、建议、方案。"

    def test_no_chain_analyzer_fires_below_sample_guard(self):
        for fn_id, fn, _ in semantic_chain.CHAIN_ANALYZERS:
            with self.subTest(analyzer=fn_id):
                self.assertEqual(fn(self.SHORT).issues, [])


# ---------------------------------------------------------------------------
# Reusable fixtures. Each one is a triple-quoted string with explicit blank
# lines between paragraphs so ``split_paragraphs`` sees more than one block.
# ---------------------------------------------------------------------------

_THREE_PART_MACHINE = (
    "本章从三方面展开。首先介绍研究背景。其次分析核心问题。最后给出对策建议。\n\n"
    "本章从三个维度展开。一是战略层面，强调客户响应与品牌一致性。二是组织层面，"
    "重在权责划分与跨部门协作。三是技术层面，关注工单分配算法的优化空间。\n\n"
    "进一步，从三种方法展开。第一是访谈法，访谈 6 位部门经理收集一手素材。"
    "第二是问卷法，对 120 位客户开展问卷调查以验证假设。第三是案例法，选取"
    "对比案例观察差异化表现，最终把三种方法汇聚到工单分级模型中。结尾段。\n\n"
)

_THREE_PART_HUMAN = (
    "本章从制度起源开始讨论。19 世纪末工厂制度的演变重塑了工人关系，工人从被动"
    "服从到逐步参与管理，权利意识逐渐萌芽。后续章节将沿这条历史脉络展开。\n\n"
    "本章以 XYZ 公司为案例，先分析背景，再识别问题。该公司成立于 2003 年，"
    "总部位于上海，员工 1200 人，年营收 18 亿元，下设 6 个事业部。\n\n"
)

_AUTHOR_MACHINE = (
    "本章相关研究。\n\n"
    "张三(2019)指出企业数字化转型具有重要价值。\n\n"
    "李四(2020)指出数字化是企业核心能力。\n\n"
    "王五(2021)指出流程数字化是基础。\n\n"
    "赵六(2022)指出组织数字化是关键。\n\n"
    "钱七(2023)指出文化数字化是落地保障。\n\n"
    "孙八(2024)指出战略数字化是顶层设计。\n\n"
    "周九(2025)指出生态数字化是连接枢纽。\n\n"
    "本章小结：综述结论显示以上研究共同确认了数字化的方向，但较少讨论"
    "分层落地机制与中小企业样本，本章将逐条对照本研究的对象与方法。\n\n"
)

_AUTHOR_HUMAN = (
    "本章以主题归类的方式综述既有研究。关于激励机制，本研究借鉴期望理论与"
    "目标设置理论的成果，结合中国情境对薪酬结构做出调整。本章不堆叠作者，"
    "而是把多位学者的观点组织成 3 个主题段落，逐步深入本研究的核心问题。"
    "张三(2019)与李四(2020)的结论共同支撑了本研究对激励机制的假设。\n\n"
)

_METHOD_MACHINE = (
    "本章综合运用 SWOT 模型、PEST 模型和波特五力模型和平衡计分卡理论对 XYZ"
    "公司进行多维度分析，但具体每个方法如何应用并未详细说明。\n\n"
    "本段需要逐方法说明适用维度，删除并列堆叠，转而挑选最贴近研究问题的"
    "1-2 个方法，配合访谈与问卷数据，进一步验证研究假设并形成可落地的对策"
    "建议，使论文逻辑更清晰，避免堆砌框架导致读者难以判断每个工具的实际"
    "作用，使后续论证具备可追溯的因果链。后续章节将仅保留一种主导工具，"
    "其余工具作为辅助证据引用，避免读者在多个框架间反复切换，提升论证"
    "聚焦度与可读性。\n\n"
)

_METHOD_HUMAN = (
    "本研究以 XYZ 公司为案例，先用访谈识别问题，再用问卷验证因果，最后用"
    "回归模型估计影响。整个研究流程围绕一个主导方法（访谈）展开，其余方法"
    "作为补充证据而非并列堆叠。每一处方法引用都对应明确的数据来源与口径。"
    "本研究偏好有边界的工具选择：1 个主导方法 + 1 个支撑方法。\n\n"
)

_ABSTRACT_MACHINE = (
    "本文针对 XYZ 公司售后响应慢的问题，提出了基于工单分级的改进方案。"
    "本文研究了 2022-2023 年的工单数据与客户投诉数据，构建了分级响应模型。"
    "结果表明，分级方案使响应时长下降 42%，投诉率下降 18%。"
    "本文的主要贡献在于提出一种适用于中小制造企业的售后分级模型，并量化其"
    "对响应时长与投诉率的影响。研究局限在于样本仅限于一家公司，模型的可"
    "推广性需要在后续研究中进一步验证。本研究对类似企业的售后管理具有"
    "参考价值。实验结果表明，干预组表现优于对照组，差异达到统计显著。\n\n"
)

_ABSTRACT_HUMAN = (
    "本研究以 A 公司绩效考核为案例，识别现行制度的三大问题：考核周期不"
    "合理、指标权重平均化、反馈机制缺失。研究方法采用半结构化访谈与"
    "问卷调查，对 8 个部门的 24 位员工采集数据，并使用方差分析验证指标"
    "权重的差异化。研究发现，季度考核周期的满意度比月度考核高 1.4 分。\n\n"
)

_VAGUE_MACHINE = (
    "该公司目前存在诸多问题，亟需优化。\n\n"
    "当前管理制度有待进一步完善，面临诸多挑战，本研究认为应当全面加强各方面建设以"
    "适应未来发展。\n\n"
    "此外，相关部门亟需提升能力，员工激励亟需完善，整体效率亟需改进，工作协同亟需"
    "加强，决策路径亟需优化，本章逐项展开后续分析。\n\n"
    "对这一系列笼统问题，本文逐项展开分析，明确每个问题的具体表现、度量方式与改进"
    "路径，避免只喊'亟需优化'而缺乏可衡量的改进目标，使后续研究有可落地的抓手。\n\n"
)

_VAGUE_HUMAN = (
    "本公司 2023 年客户投诉率为 8.6%，高于行业均值 3.1 个百分点。售后"
    "响应时长从 2022 年的 12 小时升至 36 小时，问题集中在 4-7 月的促销季。"
    "考核区分度持续走低，A 档占比由 2020 年的 18% 降至 2023 年的 5%。"
    "这一组具体指标将构成本文后续章节的论证起点。\n\n"
)

# IMPORTANT: keep "客户/公司/问卷/年报/访谈" markers AWAY from these percentages
# so the source-anchor heuristic does not falsely legitimate un-anchored claims.
_UNSUPPORTED_MACHINE = (
    "运营效率提升 20%。差异达到 30% 的统计显著性。复购率提升 15%。\n\n"
    "该项在区域内排名第一。第二季度营收增长 18%，库存周转天数下降 12%。\n\n"
    "产品不良率下降 9%。次月流失率减少 5%。返修率降低 7 个百分点。\n\n"
    "上述数字读起来密集而缺乏来源，但每一项都需要给出样本、时间和口径。"
    "无法核实时应改为定性描述并标注待补数据，避免给读者留下空洞印象，"
    "让后续论证回到可核验的数据基础之上，使每一条结论都能被读者复算，"
    "也使论文的学术可信度得到基本保障。\n\n"
)

_UNSUPPORTED_HUMAN = (
    "根据 2023 年 12 月客户问卷（N=120），客户满意度从 3.8 分升至 4.5 分"
    "（5 分制）。根据行业协会 2023 年统计，该公司区域市场份额为 18%，"
    "位列第一。根据公司年报，2023 年营收同比增长 18%，库存周转天数下降"
    "12%（样本为月度数据，由财务部提供）。所有数字均给出可核验来源。\n\n"
)

_MACRO_MACHINE = (
    "在数字化浪潮的时代背景下，企业必须顺应历史趋势才能推动行业变革。\n\n"
    "我们正处于新时代，时代背景赋予了战略高度。\n\n"
    "我们肩负战略使命，推动变革，升华历史意义。这种宏观叙事在不同章节反复出现，"
    "但缺少与企业案例的连接。本研究将把上述宏观叙事与企业数据对齐，把'数字化浪潮'"
    "具体到工单分级系统的升级路径，避免堆砌宏大词，确保论证回到具体问题，"
    "使每一段宏观表述都有可追溯的因果链支撑，避免空洞叙事影响论证质量。\n\n"
)

_MACRO_HUMAN = (
    "XYZ 公司 2022 年启动 ERP 升级，目标是解决生产排程混乱导致的交付"
    "延误问题。访谈显示，4 个部门反映排程表每周更新两次仍无法满足新"
    "订单，库存周转天数从 32 天升至 45 天。后续章节将围绕这一具体问题"
    "逐步展开，不会把单一企业的问题扩展到行业或时代层面。\n\n"
)

# Evidence-chain fixture: every claim lacks N=, no source markers attached.
_EVIDENCE_MACHINE = (
    "整体效率提升 20%。准时率提升 30%。缺陷率下降 15%。\n\n"
    "问卷显示满意度高。访谈发现流程慢。调研表明激励不足。\n\n"
    "改进方案实施后，整体表现明显提升，员工反映积极，但缺少第三方核验。"
    "本研究所有结论均基于上述定性观察，缺乏样本说明与统计口径，导致证据链"
    "断裂，需要后续章节补充样本、来源与口径，使结论具备可追溯性。本研究"
    "拟在第四章引入 2023 年度的工单与问卷数据，用以量化每一处断言，"
    "并把每条结论的来源标注到具体的部门、月份与样本范围，确保结论可复核。\n\n"
)

_EVIDENCE_HUMAN = (
    "根据 2023 年 12 月客户问卷（N=120），满意度均值为 4.5 分（5 分制"
    "李克特量表）。对 6 名部门经理的访谈显示，4 人认为审批责任划分"
    "不清，访谈时长平均 45 分钟，访谈记录已编码存档。第三方机构未参"
    "与本次研究，所有结论均限于本案例样本范围，不外推到其他企业。\n\n"
)


# ---------------------------------------------------------------------------
# Per-analyzer tests
# ---------------------------------------------------------------------------


class ThreePartRuleTest(unittest.TestCase):
    def test_machine_text_fires(self):
        report = semantic_chain.analyze_three_part(_THREE_PART_MACHINE)
        self.assertIn("chain_three_part_rule", _ids(report))

    def test_human_text_stays_silent(self):
        self.assertEqual(
            semantic_chain.analyze_three_part(_THREE_PART_HUMAN).issues, []
        )


class AuthorListingTest(unittest.TestCase):
    def test_machine_text_fires(self):
        report = semantic_chain.analyze_author_listing(_AUTHOR_MACHINE)
        self.assertIn("chain_author_listing", _ids(report))

    def test_human_text_stays_silent(self):
        self.assertEqual(
            semantic_chain.analyze_author_listing(_AUTHOR_HUMAN).issues, []
        )


class MethodNameTest(unittest.TestCase):
    def test_machine_text_fires(self):
        report = semantic_chain.analyze_method_name(_METHOD_MACHINE)
        self.assertIn("chain_method_name", _ids(report))

    def test_human_text_stays_silent(self):
        self.assertEqual(
            semantic_chain.analyze_method_name(_METHOD_HUMAN).issues, []
        )


class AbstractTemplateTest(unittest.TestCase):
    def test_machine_text_fires(self):
        report = semantic_chain.analyze_abstract_template(_ABSTRACT_MACHINE)
        self.assertIn("chain_abstract_template", _ids(report))

    def test_human_text_stays_silent(self):
        self.assertEqual(
            semantic_chain.analyze_abstract_template(_ABSTRACT_HUMAN).issues, []
        )


class ConclusionEchoTest(unittest.TestCase):
    def test_identical_open_and_close_fires(self):
        chapter_text = (
            f"第一章 研究背景\n\n{_ABSTRACT_MACHINE}\n\n"
            f"第二章 现状描述\n\n{_ABSTRACT_MACHINE}\n\n"
            f"第三章 结论\n\n{_ABSTRACT_MACHINE}\n\n"
        )
        report = semantic_chain.analyze_conclusion_echo(chapter_text)
        self.assertIn("chain_conclusion_echo", _ids(report))

    def test_distinct_close_stays_silent(self):
        unique_close = (
            "本研究核心结论：在工单分级干预下，干预组响应时长由 36 小时降至 "
            "21 小时，对照组维持 35 小时。6 个月累计带来 12 万元成本节约，"
            "通过了 1% 显著性水平的差异检验。本研究局限在于仅覆盖一家企业，"
            "未来可拓展至多企业的对照实验。本研究的可推广性需要在更广样本中"
            "进一步验证，本研究的对策建议因此采用分阶段试点的方式逐步落地。"
        )
        chapter_text = (
            f"第一章 研究背景\n\n{_ABSTRACT_MACHINE}\n\n"
            f"第二章 实证结果\n\n{unique_close}\n\n"
        )
        report = semantic_chain.analyze_conclusion_echo(chapter_text)
        self.assertNotIn("chain_conclusion_echo", _ids(report))


class VagueProblemTest(unittest.TestCase):
    def test_machine_text_fires(self):
        report = semantic_chain.analyze_vague_problem(_VAGUE_MACHINE)
        self.assertIn("chain_vague_problem_statement", _ids(report))

    def test_human_text_stays_silent(self):
        self.assertEqual(
            semantic_chain.analyze_vague_problem(_VAGUE_HUMAN).issues, []
        )


class UnsupportedQuantificationTest(unittest.TestCase):
    def test_machine_text_fires(self):
        report = semantic_chain.analyze_unsupported_quantification(_UNSUPPORTED_MACHINE)
        self.assertIn("chain_unsupported_quantification", _ids(report))

    def test_human_text_stays_silent(self):
        self.assertEqual(
            semantic_chain.analyze_unsupported_quantification(_UNSUPPORTED_HUMAN).issues,
            [],
        )


class MacroNarrativeTest(unittest.TestCase):
    def test_machine_text_fires(self):
        report = semantic_chain.analyze_macro_narrative(_MACRO_MACHINE)
        self.assertIn("chain_macro_narrative", _ids(report))

    def test_human_text_stays_silent(self):
        self.assertEqual(
            semantic_chain.analyze_macro_narrative(_MACRO_HUMAN).issues, []
        )


class EvidenceChainTest(unittest.TestCase):
    def test_machine_text_fires(self):
        report = semantic_chain.analyze_evidence_chain(_EVIDENCE_MACHINE)
        self.assertIn("evidence_chain_completeness", _ids(report))

    def test_human_text_stays_silent(self):
        self.assertEqual(
            semantic_chain.analyze_evidence_chain(_EVIDENCE_HUMAN).issues, []
        )


class ProblemTraceTest(unittest.TestCase):
    def test_disconnected_problems_and_recommendations_fire(self):
        chapters = (
            # Chapter 1 - background.
            "第一章 研究背景\n\n本研究关注制造业绩效管理与售后流程问题。\n\n",
            # Chapter 2 - methodology.
            "第二章 研究方法\n\n本研究采用访谈法与问卷法收集一手数据。\n\n",
            # Chapter 3 - problem chapter (heavy on 售后响应 / 库存周转 / 培训 等).
            "第三章 问题分析\n\n"
            "XYZ 公司售后响应慢、库存周转偏高、培训频次不足。员工反映流程冗长"
            "、审批环节多、考核反馈滞后。这一系列问题直接拉低了客户满意度。\n\n",
            # Chapter 4 - empirical.
            "第四章 实证检验\n\n回归结果显示核心解释变量在 1% 显著性水平下显著。\n\n",
            # Chapter 5 - recommendation with totally unrelated keywords.
            "第五章 对策建议\n\n"
            "加强品牌宣传、优化店面陈列、推动数字化办公、夯实企业文化、"
            "升级门店装修、拓展渠道布局、丰富激励工具、加大培训投入。\n\n",
        )
        report = semantic_chain.analyze_problem_trace("\n".join(chapters))
        self.assertIn("cross_section_problem_trace", _ids(report))

    def test_connected_problems_and_recommendations_silent(self):
        text = (
            "第三章 问题分析\n\n"
            "XYZ 公司售后响应慢、库存周转偏高、培训频次不足。员工反映流程冗长"
            "、审批环节多、考核反馈滞后，客户满意度持续走低。\n\n"
            "第五章 对策建议\n\n"
            "针对售后响应慢、库存周转偏高、培训频次不足，对应改进。售后"
            "响应：24 小时首次响应，48 小时闭环。库存周转：从 45 天降至 32"
            "天。培训频次：每月一次。审批环节：从 5 个减至 3 个，并明确责任"
            "人。考核反馈：每月一次书面反馈，季度复盘。客户满意度目标："
            "由 3.8 分提至 4.5 分，逐项对齐问题章列出的具体表现。\n\n"
        )
        self.assertNotIn(
            "cross_section_problem_trace",
            _ids(semantic_chain.analyze_problem_trace(text)),
        )


class ChainAggregatorTest(unittest.TestCase):
    def test_chain_analyze_returns_at_least_five_ids(self):
        # A dense machine-style fixture expected to surface most chain
        # dimensions. We assert on the lower bound, not the exact subset.
        fixture = (
            "本章针对 XYZ 公司问题展开。首先介绍背景。其次分析问题。最后给出对策。\n\n"
            "本章从三个维度展开。一是战略层面。二是组织层面。三是技术层面。\n\n"
            "张三(2019)指出数字化重要。李四(2020)指出组织重要。"
            "王五(2021)指出流程重要。赵六(2022)指出文化重要。\n\n"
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
        report = semantic_chain.chain_analyze(fixture)
        self.assertGreaterEqual(len(report.issues), 5)


if __name__ == "__main__":
    unittest.main()
