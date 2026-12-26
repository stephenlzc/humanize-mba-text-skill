# Humanize MBA Text — 中文 MBA 论文去模板腔与表达优化

[![CI](https://github.com/stephenlzc/humanize-mba-text-skill/actions/workflows/ci.yml/badge.svg)](https://github.com/stephenlzc/humanize-mba-text-skill/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.11%2B-blue.svg)](https://www.python.org/)

面向中国 MBA / EMBA 毕业论文的**表达层优化**工具：定位并改写文本里的模板腔、AI 套话与机械结构，同时用确定性脚本守住底线——**数字不能改、文献引用不能丢、否定结论不能反转**。

> **一句话定位**：本仓库**改说法，不改判断**。选题、五章结构、证据链与对策质量交给姐妹项目 [MBA-thesis-writing-guidance](https://github.com/stephenlzc/MBA-thesis-writing-guidance)，两者配套使用最顺。

---

## 为什么做 v2.0：从「换词降 AI 率」转向「自然表达 + 事实保真 + 合规留痕」

- **换同义词式改写正在失效**：知网在 2026 年 1 月发布的 AIGC 检测 4.0 官方公告中明确提出「文本—语义—逻辑」三层识别，并强化了对人机混写中「非实质性表达变换」的识别能力（[知网官方公告](http://mp.weixin.qq.com/s?__biz=MzAwMTI4NTE0OA==&mid=2247551121&idx=1&sn=871dd9b956c24848f9fa7f000bf218e7)）。单纯拿替换词表洗一遍，既容易把文章改坏，也难有稳定效果。
- **高校要的是透明与可追溯**：2026 年 5 月《规范研究生学位论文与实践成果中人工智能工具使用指南》发布后，多所高校陆续要求提交《AI 工具使用声明》、脚注披露工具使用环节，或保存提示词、修改痕迹与多版本记录（[中国教育和科研计算机网报道](https://cernet.edu.cn/info/focus/rd_xin_wen/202610/t20261029_2788123.shtml)）。
- **因此本 Skill 不承诺「包过任何 AIGC 检测」**。`ai_score` 只是内部规则密度参考分（0–100），不代表知网、维普或任何第三方系统的检测结果。它帮你把话写得像具体业务现场的人写的，并确保事实不被润色带跑、修改过程说得清楚。

---

## 特性一览

- **统一检测引擎**（`scripts/detect_ai_patterns.py`）：66 类 TOML 正则规则（242 条正则）+ 5 个散文结构分析器（段落级句长 CV、段长 CV、段首末模板、结构均一性、章节章法）+ 10 个跨段模板/链式统计 + 按句聚合的 `high_risk_annotations`。一次扫描，一处出结果。
- **一致的评分与计划**：TOML 的 `weight` 真正参与打分；`modify_plan` 覆盖全部正则与分析器问题（`modify_plan` 清空即没有剩余命中）。
- **事实锚点保真门**（`scripts/fact_guard.py`）：改写前后比对百分比、金额、年份、样本量、文献标号 `[12]`、作者-年份引用、图表编号与关键否定结论（如「未通过」被改成「通过」）；区分硬锚点与「三个方面」这类软计数，减少误报。
- **安全格式自动修复**（`feedback_generator.py --apply`）：白名单机制只清理多余空白，不执行外部 JSON 传来的任意正则，绝不覆盖原稿。
- **与姐妹项目分工清晰**：五章写作课、选题闸门、理论菜单不在本仓库重复维护，统一链接到 [`MBA-thesis-writing-guidance`](https://github.com/stephenlzc/MBA-thesis-writing-guidance)。
- **测试与 CI 公开**：零第三方依赖的核心检测逻辑在 Python 3.11 / 3.13 上跑完整单元测试与 CLI 冒烟测试。

---

## 安装与作为 Skill 加载

### 1. 克隆仓库

要求 **Python ≥ 3.11**（使用标准库 `tomllib`）。核心检测、保真与反馈功能**不需要安装任何第三方包**。

```bash
git clone https://github.com/stephenlzc/humanize-mba-text-skill.git
cd humanize-mba-text-skill
```

### 2. 接入 Agent Skill 目录

`SKILL.md` 中的 `name` 是 `humanize-mba-text`。为了让按目录名识别的宿主正确加载，建议把仓库软链为各宿主技能目录下的 `humanize-mba-text`（按你使用的宿主选择，把 `<...>` 替换成本仓库实际路径）：

```bash
# 通用 Agent Skills 目录（Codex 等）
mkdir -p ~/.agents/skills
ln -sfn "$PWD" ~/.agents/skills/humanize-mba-text

# 如果你使用 Claude Code
mkdir -p ~/.claude/skills
ln -sfn "$PWD" ~/.claude/skills/humanize-mba-text
```

也可以直接把仓库克隆到对应技能目录并重命名目录为 `humanize-mba-text`。

---

## 快速开始（每条命令都可在任意目录执行）

下面命令假设你在仓库根目录。把 `input.txt` 换成你的论文段落文件（UTF-8 编码）。

### 1. 统一检测（推荐主入口）

```bash
python3 scripts/detect_ai_patterns.py input.txt --output report.json
python3 scripts/detect_ai_patterns.py input.txt --format markdown --output report.md
```

报告里重点看三个字段：

- `high_risk_annotations`：**按句聚合**的高风险句子列表，附触发规则、短语替换建议与示例改写对。适合直接交给大模型逐句改说法。
- `modify_plan`：按严重程度（high → medium → low）排序的改写清单，包含模板方向与参考示例。正则和分析器问题都在里面。
- `matches`：逐条命中的原始列表，带真实 `line_number` 和 `char_start/char_end`。

### 2. 生成可读的修改建议（或做安全格式清理）

```bash
# 直接吃第 1 步的 report.json
python3 scripts/feedback_generator.py report.json --text input.txt --output feedback.md

# 自动修复中英文间多余空格等纯格式问题：另存 input_fixed.txt，不动原稿
python3 scripts/feedback_generator.py report.json --text input.txt --apply
```

安全说明：`--apply` 只执行内置白名单空白规则，**不会**拿 JSON 里的自定义正则去删词；找不到对应字段或传了不认识的 JSON 时，会报错并以退出码 `2` 结束，绝不静默输出「0% 低风险」。

### 3. 兼容入口 `multi_detector.py`

如果你习惯用 `multi_detector.py`（或旧脚本调用它的类），它现在走同一个统一引擎，可以直接跑：

```bash
python3 scripts/multi_detector.py input.txt -o report.md
python3 scripts/multi_detector.py input.txt --format json -o det.json --plan plan.json
python3 scripts/feedback_generator.py det.json --text input.txt -o feedback.md
python3 scripts/feedback_generator.py plan.json --text input.txt -o feedback_from_plan.md
```

上面四种 JSON 文件都可以互相喂给 `feedback_generator.py`，分数口径完全一致（`humanization_score = 1 - final_probability`）。

### 4. 改写后的必做一步：事实保真校验

把你改写前后的文本分别存为 `before.txt` 和 `after.txt`：

```bash
python3 scripts/fact_guard.py --original before.txt --revised after.txt
# 自动化流水线（不通过就返回退出码 1）：
python3 scripts/fact_guard.py --original before.txt --revised after.txt --strict --json fact_report.json
```

它会拦截：

- 百分比、金额、年份、样本量等硬数字被改值或漏掉；
- `[12]`、`张三(2020)`、`图1-1` 等引用与编号丢失；
- 原稿没有的新增硬数字（防模型顺手编个看似合理的百分比）；
- 「未通过检验 / 不显著 / 负相关 / 不支持假设」被润色成相反方向。

而「3 个方面」改成「以下几个方面」、把 `N=240` 写成「240 份问卷」这类正常表达变化不会被误判为失败（细节见 `scripts/fact_guard.py` 顶部注释）。

---

## 推荐的 Agent 改写流程

1. **先判断该不该改**：只有模板腔重、句子整齐到像流水线、套话空转的段落才需要改；本来就自然具体的段落不要过度重写（避免误伤）。
2. **跑检测 → 读 `high_risk_annotations`**：按句定位问题。
3. **逐句改说法**：参考 [`references/rewrite-guide.md`](references/rewrite-guide.md) 的分章节示例与 `references/ai-writing-patterns.md`。
   - 打破「随着……的发展」「一方面……另一方面……综上所述」的固定壳子，从具体企业动作或指标落差直接起笔；
   - 文献综述按主题归纳与比较，不要「张三说、李四说」排队；
   - 对策写清谁做、怎么做，但不新增原文没有的预算数字或时间节点；
   - 保留学术语体，不故意加「有趣的是」「令人惊讶的是」。
4. **跑 `fact_guard.py`**：确认硬锚点 100% 保留、无新增编造数字。
5. **复检与人工确认**：再跑一次 `detect_ai_patterns.py` 确认 `modify_plan` 清空；由作者本人通读定稿，并按学校规定披露 AI 使用情况。

### 与姐妹项目的衔接

选题、大纲、理论选型、证据链、问题与对策是否一一对应，请先看 [MBA-thesis-writing-guidance](https://github.com/stephenlzc/MBA-thesis-writing-guidance)：

- 落笔行文习惯：[`references/prose.md`](https://github.com/stephenlzc/MBA-thesis-writing-guidance/blob/main/references/prose.md)
- 分章详细写法：[`references/chapters/`](https://github.com/stephenlzc/MBA-thesis-writing-guidance/tree/main/references/chapters)
- 通用格式底线（学校模板优先）：[`references/format-standards.md`](https://github.com/stephenlzc/MBA-thesis-writing-guidance/blob/main/references/format-standards.md)

---

## 项目结构

```text
humanize-mba-text-skill/
├── SKILL.md                         # Skill 入口路由与执行契约（给 Agent 读）
├── README.md                        # 中文主说明（本文件）
├── README_EN.md                     # 英文说明
├── FEATURE.md                       # 历史版本记录（v1.2–v1.4）
├── docs/
│   ├── usage-and-schema.md          # v2 统一 JSON 契约、评分口径与安全边界
│   ├── cv-report.md                 # 句长 CV 报告说明
│   └── semantic-chain-analyzers.md  # 跨段链式分析器设计说明
├── references/
│   ├── rewrite-guide.md             # 唯一人读改写策略：三主线、五章示例、自检清单
│   ├── ai-writing-patterns.md       # AI 写作特征补充说明
│   ├── chinese-paper-humanization-rules.toml  # 规则加载入口（指向 rules/）
│   └── rules/
│       ├── index.toml               # 渐进式规则索引
│       ├── chapter-categories.toml  # 章节类型识别规则
│       ├── metrics.toml             # 连接词/第一人称/并列词表
│       └── categories/*.toml        # 6 个规则文件，共 66 类正则规则
├── scripts/
│   ├── rule_loader.py               # TOML 加载（进程内缓存）
│   ├── detect_ai_patterns.py        # 主检测器：统一管线 + 唯一 CLI 主入口
│   ├── multi_detector.py            # 统一引擎的兼容封装（旧类名/CLI 可用）
│   ├── feedback_generator.py        # 修改建议报告与白名单安全格式修复
│   ├── fact_guard.py                # 事实锚点保真门
│   ├── detect_compare.py            # 改写前后句长 CV 对比报告
│   └── analyzers/                   # 散文统计、跨段统计、按句聚合与改写计划
└── tests/                           # 公开单元测试与 CLI 契约测试（私有语料测试除外）
```

> 仓库不包含 `human-writing-paper/`（真实学位论文语料）、`AI_artifact_detection/` 及调用外部 LLM 生成样本的本地校准脚本；它们被 `.gitignore` 明确排除，从未进入公开仓库历史。

---

## 运行测试

```bash
python3 -m unittest discover -s tests
```

所有核心测试只依赖标准库；若本地依赖了私有校准脚本的几项测试，默认被 `.gitignore` 排除在公开仓库之外。CI 在每次 push / PR 时在 Python 3.11 和 3.13 上运行全部公开测试和干净目录下的 CLI 冒烟测试。

## 学术诚信与合规说明

- 本工具只做语言与表达层面的辅助，不生成参考文献，不替代作者的实证工作、访谈和判断。
- 涉及企业内部数据请先取得授权并脱敏，遵守学校关于数据安全与保密的要求。
- 是否可以使用 AI 辅助润色、需要怎样标注，请以本校研究生院最新规定为准，并保留好你的原稿与修改记录。

## 许可证

本仓库代码与文档基于 [MIT License](LICENSE) 发布。

---

相关项目：

- [MBA-thesis-writing-guidance](https://github.com/stephenlzc/MBA-thesis-writing-guidance)：MBA 论文选题、结构、证据与行文写作指导（姐妹项目）
- [humanizer-academic-zh](https://github.com/cangtianhuang/humanizer-academic-zh)：中文学术语感改写参考
