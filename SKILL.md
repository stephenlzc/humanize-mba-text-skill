---
name: humanize-mba-text
license: LicenseRef-MITNC-1.1
description: >
  去除中文文本中的 AI 生成痕迹与模板腔，使其更符合中国 MBA 毕业论文的自然写作风格，并通过事实锚点校验防止数字与引用被改坏。
  当用户提到"去 AI 痕迹"、"去除 AI 写作痕迹"、"MBA 论文改写"、"让这段文字更像人写的"、"去除机器感"、"论文润色留痕"、"Word修订稿"、"AI使用声明"等关键词时触发。
  选题、开题、五章结构、证据链、对策太空请接到 mba-thesis-writing-guidance；本 Skill 改说法、不改判断。
---

# 去除 AI 写作痕迹 - MBA 论文表达优化

> **本文档是路由清单（manifest）**：只保留边界、工作流和入口。具体改写方法与分章节示例读 `references/rewrite-guide.md`；选题与结构判断交给姐妹项目。

## ⚠️ 默认交付：改写任务必须直接交出改写后的正文

**当用户说「帮我改一下 / 去 AI 痕迹 / 润色这段（篇）/ 让它更像人写的」时，必须实际交付改写后的完整文本（或写回文件 / 生成 Word 修订稿），不能只给检测报告或修改建议清单。**

- **只做检测 / 只列建议 = 任务没完成**，除非用户明确说「只检测、不要改」。
- 脚本本身不含大模型：`detect_ai_patterns.py` 只负责**检测定位**并给出 `modify_plan` / `high_risk_annotations` 建议；`feedback_generator.py --apply` **只清理空格等机械格式**，不改句式、不换词、不删词。**真正的「改说法」由你（宿主 Agent）按报告逐句完成**，必要时用自身语言能力改写，再用 `fact_guard.py` 校验。
- 执行顺序（缺一不可）：读全文 → 跑检测 → **你逐句改写**（只改高密度/被打标/确实模板化的句子）→ 产出改写后的完整文本 → `fact_guard.py --original 原稿 --revised 改稿 --strict` 通过 → 再跑检测确认 `modify_plan` 清空或明显减少 → 交付并汇报前后对比。
- 用户给的是 `.docx` 时：用 `docx_redline.py extract` 提取文本（或直接读原文）→ 你改写并另存 `revised.txt`/`revised.docx` → `docx_redline.py redline` 生成 Word 原生修订稿并自检 → 交付带修订痕迹的 `.docx` 与校验结果。
- 交付前自查：
  - [ ] 确实给出了改写后的完整文本/文件（不是只有 report.json / 建议列表）
  - [ ] 数字、引用、图表编号、否定结论等事实锚点原样保留（`fact_guard` 通过）
  - [ ] 没有把自然、具体的段落也整篇重写；没有编造新数据或文献
  - [ ] 复检结果（`modify_plan` 是否清空/减少）已告知用户

## 任务目标与边界

把带有明显模板腔、AI 套话的中文 MBA 论文段落改写为自然、克制、具体的学术表达，同时做到：

1. **改说法，不改判断，不改事实**：不编造新数字、新文献、新访谈；保留原稿的数据、引用编号、图表编号与否定结论。
2. **不和姐妹项目抢职责**：选题、开题、五章结构、证据链、问题—原因—对策对应关系交给 [MBA-thesis-writing-guidance](https://github.com/stephenlzc/MBA-thesis-writing-guidance)（行文习惯见其 `references/prose.md`，分章写法见其 `references/chapters/`，学校优先原则见其 `references/format-standards.md`）。
3. **合规与诚信**：本 Skill 用于提升作者已有内容的表达质量与可读性，**不承诺规避或降低任何商业 AIGC 检测系统的判定结果**。
   - 知网 2026-01-08 的 AIGC 检测 4.0 升级强调「文本—语义—逻辑」三层识别与对非实质性表达变换的抗干扰；**2026-10-24 晚又完成 V4.5 升级**（知网登录页 10-23 预告，10-24 22:00–25 02:00）。11 月澎湃等媒体报道多篇未改动文稿由「绿」转「红」；知网客服 11-17 回应称升级后疑似率更高、目前属于「版本迭代的过渡阶段」，疑似率仅作参考、不是最终依据，可申请人工复核。
   - **不要因一次标红就全文推倒重写，更不要用同义词批量替换、隐藏字符或故意写病句。** 先核对本校当批次要求与官方报告里真正被标红的段落/章节，再按段处理（见下方 `paragraph_risk`）。规范通顺的学术文字、作者姓名、项目名称、录音转写本身就可能被误标。
   - 2026 年高校普遍要求 AI 使用声明与过程留痕；提醒用户保留原稿、修改记录、原始数据与访谈材料，必要时凭 `docx_redline.py` / `revision_log.py` 产出的材料申请人工复核。时间线与来源见 [`docs/cnki-2026-aigc-updates.md`](docs/cnki-2026-aigc-updates.md)（区分官方事实 / 媒体报道 / 未证实传言）。
4. **数据安全**：含企业内部数据、客户信息、未公开经营指标的内容先做脱敏；不把涉密材料发往外部接口。

### 推荐协作顺序

1. 先用 `mba-thesis-writing-guidance` 把选题、结构、证据立住，并按 `references/prose.md` 尽量写顺；
2. 成节之后仍整齐、仍像模板的部分，用本 Skill 检测 → 逐句改写 → 事实保真校验；
3. 再回到对方的改稿清单，核对主线、问题-对策对应与数字有没有被润色带跑。

## 检测与改写工作流

```
输入文本
  → [统一检测] scripts/detect_ai_patterns.py 生成一份报告（matches + high_risk_annotations + modify_plan）
  → [语义评审] scripts/semantic_review.py prepare → 你（宿主 LLM）按 rubric 逐段打分 → apply 合并
  → [反馈整理] scripts/feedback_generator.py 输出可读修改清单（可选 --apply 仅清理空白格式）
  → [逐句改写] 按 high_risk_annotations / modify_plan / 语义评审与 references/rewrite-guide.md 改说法（只改该改的句子）
  → [保真校验] scripts/fact_guard.py 核对改写前后的数字、引用、图表编号与结论极性
  → [复检收敛] 再跑检测确认 modify_plan 清空（modify_plan 为空 ⇔ matches 为空）
```

### 语义评审（LLM）：补足规则检测的语义盲区

规则只能抓词形与统计规律，**读不懂「这句话到底空不空泛、因果成不成立、证据支不支持作者判断」**。因此统一检测后增加一层**语义评审**：默认由你（宿主 LLM）按评审包里的 rubric 对内容类规则密度最高的散文段落逐段打 1–5 分（`template_tone` / `specificity` / `evidence_support` / `logical_flow` / `author_voice`）并给 `verdict`（keep/polish/rewrite）与理由；也可选用任意 OpenAI 兼容 API 自动完成。

```bash
# 1) 生成评审包 + 待填结果模板（宿主 LLM 默认用这条路径，无需 API Key）
python3 scripts/semantic_review.py prepare --report report.json --text input.txt \
    --out semantic_review_pack.json --result-template semantic_review_result.json --top 12

# 2) 你（宿主 LLM）读 pack.units，按 pack.instructions/rubric 填写 semantic_review_result.json
#    （每个 unit 填 5 个 1–5 整数分 + verdict + reason；可选 suggested_rewrite；不编造数据）

# 3) 校验并合并回报告 JSON，同时输出带语义评审章节的 Markdown
python3 scripts/semantic_review.py apply --report report.json --review semantic_review_result.json \
    --pack semantic_review_pack.json --out report_with_semantic.json --out-md report_with_semantic.md

# 可选：若环境有 OpenAI 兼容 API Key（LLM_API_KEY / DEEPSEEK_API_KEY 等），可自动评分
LLM_API_KEY=sk-... python3 scripts/semantic_review.py call --pack semantic_review_pack.json \
    --out semantic_review_result.json --model deepseek-chat --base-url https://api.deepseek.com/v1
```

- 评审包自动跳过表格/图注/标题碎片，只选中文占比≥50%、有内容类规则命中的散文段落（默认 Top 12）。
- `semantic_template_score` = `(template_tone 均分-1)/4×100`，**是 LLM 主观语义评分，不是任何平台的检测结果**；不能作为学术不端认定依据。
- 调用外部 API 前确认内容可外发；涉密/企业内部未公开材料先脱敏。
- 评审结果落位：`report["semantic_review"]`（含 averages / semantic_template_score / semantic_verdict / items / global_findings）。

所有脚本仅依赖 Python 3.11+ 标准库，且可在**任意工作目录**直接运行（内部已自举项目根路径）。

```bash
# 1. 统一检测（JSON 报告含 matches / modify_plan / high_risk_annotations）
python3 scripts/detect_ai_patterns.py input.txt --output report.json
python3 scripts/detect_ai_patterns.py input.txt --format markdown --output report.md

# 2. 反馈建议（直接消费上面的 report.json，不会再出现 0% 假绿灯）
python3 scripts/feedback_generator.py report.json --text input.txt --output feedback.md

# 可选：安全格式自动修复（只清理空白，生成 input_fixed.txt，绝不覆盖原稿）
python3 scripts/feedback_generator.py report.json --text input.txt --apply

# 可选：兼容入口 multi_detector.py（同样可直连脚本运行；输出包含 fusion_result 与 matches）
python3 scripts/multi_detector.py input.txt --format json --output det.json

# 3. 改写前后事实保真校验（硬锚点丢失或新增数字时退出码非 0）
python3 scripts/fact_guard.py --original before.txt --revised after.txt --strict
```

### Word 修订稿（内置 `docx-trackdiff`）+ 留痕 + 声明

本 Skill 已**内嵌** [`docx-trackdiff`](https://github.com/stephenlzc/docx-trackdiff) v1.0.0 对比引擎（位于 `scripts/vendor/docx_trackdiff/`，上游 MIT 协议，无需另外 clone 或安装该工具；仅在生成 `.docx` 修订稿时需要 `lxml`：`python3 -m pip install lxml`）。

每次生成修订稿都会自动执行官方 7 项机器自检（**接受全部修订 == 新稿、拒绝全部修订 == 原稿、原图字节保留、revision id 唯一** 等），**自检不通过会自动删除输出文件并报错**，绝不交付未验证的修订稿。

```bash
# A. 最推荐：用户直接在 Word/WPS 里改出 revised.docx（完整保留学校模板样式/图片/表格），生成对比修订稿
python3 scripts/docx_redline.py redline --old draft.docx --revised revised.docx -o revised_tracked.docx \
    --log revision_log.jsonl --markdown 留痕报告.md --disclosure-out 使用声明草稿.md \
    --model "你的模型名" --school "XX大学" --author-name "作者姓名"

# B. Agent 改写纯文本时：先 extract 原稿段落，改完存 revised.txt，再生成 Word 修订稿
python3 scripts/docx_redline.py extract draft.docx -o draft.txt
# （基于 draft.txt 改写并另存 revised.txt，保留全部数字与引用）
python3 scripts/docx_redline.py redline --old draft.docx --revised revised.txt -o revised_tracked.docx \
    --log revision_log.jsonl --markdown 留痕报告.md --disclosure-out 使用声明草稿.md --strict

# 纯 txt 段落（无 .docx）也要留痕时：revision_log.py 一条命令同时跑事实校验 + 写日志 + 出声明
python3 scripts/revision_log.py --original before.txt --revised after.txt \
    --log revision_log.jsonl --markdown 留痕报告.md --disclosure-out 使用声明草稿.md \
    --template generic_statement --model "你的模型名" --school "XX大学"

# 单独生成/重生成 AI 使用声明（模板可选 generic_statement / footnote / declaration_page / unused_statement）
python3 scripts/ai_disclosure.py --list-templates
python3 scripts/ai_disclosure.py --template declaration_page --log revision_log.jsonl \
    --school "XX大学" --author "张三" -o 声明.md
```

> **Agent 执行礼仪**：改写任务完成后，主动把 `fact_check` 结论、修订稿路径、留痕文件路径汇报给用户一次即可；**不要**在对话过程中反复向用户推销或刷屏声明。若 `fact_check.passed == False`，必须明确指出丢失/新增了哪些数字或引用，提醒用户改回后再交付。`--template unused_statement` 仅当用户确实未使用 AI 时才可提供参考，严禁协助虚假声明。

## 检测结果怎么读

- `summary.ai_score`：**0–100 表达痕迹分**（v2.6 阴性校准版）。只统计**非格式类**规则（表达/语言/结构/证据/节奏/语义链），综合 severity 与权重按百字归一；它**不是 AI 生成概率**。v2.6 没有真实阳性样本，不训练黑盒模型：用 100 篇高质量人类 MBA 论文做阴性单侧权重调参（按学校分组，另 21 篇原始参考、42 篇锁定验证，阈值沿用 **≥25 high / 15–24.9 medium / <15 low**）。三组人类分数均值 3.55–3.82、最高 5.9–6.2；锁定验证集 **42/42 低于 25（TNR 100%，Wilson 95% CI 91.62%–100%）**。这只说明人类误报余量，不保证对真实 AI 文本的检出率，也不代表跨年代/学科泛化。
- `summary.format_score`：**格式规范分**（中英/数字间空格、统计符号空格等 formatting 组规则），单列展示，**不计入 `ai_score`**；`summary.ai_score_all_rules` 为全部规则（含格式类）合计，供对照；`summary.calibration_version` 为校准版本（v2.6 起 `"2.6.0"`）。纯格式问题多不会再把 AI 表达分推高。
- `paragraph_risk[]`（v2.1 新增，schema 2.2）：**段落级规则密度排行**（仅非格式类 TOML 正则命中，按 `max(段字数,100)` 归一，带 `density_score` / `density_level` / `top_rules` / `line_start..line_end` / `preview`），`paragraph_risk_summary` 给总量与最高分。**它是本地定位参考，不是知网按段判定**；请配合官方送检报告里真正标红的段落看，Markdown 报告里有 Top 10 表。
- `high_risk_annotations[]`：按句聚合的高风险句子，附该句触发的规则、短语替换建议与真实改写对。**改写时优先逐句消费它**，只改打标句，别全文推倒重写。
- `modify_plan[]`：按严重度排序的改写计划，覆盖正则与结构/链问题，含 `rewrite_template` / `recommended_replacements` / `before_after_example`。
- `matches[]`：每条带真实 `line_number` 与 `char_start/char_end`。
- `semantic_review`（v2.4 起，可选）：LLM 语义评审结果——`averages`（5 维均分）、`semantic_template_score`（0–100 主观模板腔分）、`semantic_verdict`、`items`（段落分数 / verdict / 理由）、`global_findings`。它补足规则引擎的语义盲区；不要把它当成检测平台的官方结论。

### 如果送检被标红 / AIGC 疑似率突然升高（2026-10 之后）

1. **先核对日期与版本**：2026-10-24 知网 V4.5 升级前后的报告不是一把尺子；以学校指定平台/版本与本校当批次红线为准（各校 15%–40% 不等）。
2. **看段落，不看总平均**：先看官方报告标红的段落/章节，再用 `paragraph_risk` / `high_risk_annotations` 定位本地高密度段/句；只改真有问题的那几段。
3. **警惕误判**：升级后媒体实测有纯人工论文、作者姓名、项目名称、录音转写被标红，同稿复测还会波动——正常的学术段落不要为了降分故意改乱、改口语或塞虚拟细节。
4. **留证 + 复核**：保留初稿版本、原始数据、访谈转写、导师沟通记录；用 `docx_redline.py` 生成 Word 原生修订稿、`revision_log.py` 留痕，作为向学校或平台申请人工复核的佐证（知网客服称疑似率仅参考、可发官方帮助邮箱人工复核）。

## 改写硬规则（执行前必读）

1. **不编造锚点**：原文没有的数字、百分比、样本量、文献、年份一律不准新增；改写后 `fact_guard` 报新增硬数字即为不通过。
2. **不改结论方向**：「未通过显著性检验」「不显著」「负相关」不能因为润色变成肯定结论。
3. **保持学术语体**：不要往 MBA 论文里塞「令人惊讶的是」「有趣的是」「说白了」等口语或情绪词，也不要为了显得像人而故意加无意义的第一人称。
4. **短语替换表只是参考**：`phrase_replacements` 用来启发思路，不要机械批量替换（如把「赋能」一律换成「促进」）。要看上下文换信息结构。
5. **中英混排空格清零（硬性格式要求，不允许存在）**：中文语境下，数字、英文单词/缩写、方括号引用、图表编号、统计符号与中文相邻处一律不留空格——`2024 年`→`2024年`、`ZS 公司`→`ZS公司`、`见 [48]`→`见[48]`、`图 1-1`→`图1-1`、`M = 3.263`→`M=3.263`、`p < 0.05`→`p<0.05`。`mixed_spacing` 与 `stat_symbol_spacing` 规则负责定位，`feedback_generator.py --apply` 可安全批量清理。**纯英文句子内部单词之间的正常空格必须保留，不能全篇删空格。**
6. **不误伤正常表达**：`转型`、`优化`、`机制`、`挑战` 是正常管理词汇，不该被一刀切删除；不要机械替换词语。
6. **学位与查重规范**：字数、参考文献篇数、查重率等通用参考线见 `references/rewrite-guide.md` 第四节，**学校培养手册优先**。

## 文件索引

### 规则数据（代码自动加载，平时不用手动读）

- `references/chinese-paper-humanization-rules.toml` → `references/rules/index.toml`：加载入口与轻量索引（`scripts/rule_loader.py` 支持按 group / category_id 筛选）。
- `references/rules/categories/{content,language,formatting,structure,evidence,rhythm_quality}.toml`：66 个正则规则类。
- `references/rules/chapter-categories.toml`、`references/rules/metrics.toml`：章节识别与共享词表。

### 给人和 Agent 读的参考

- [`references/rewrite-guide.md`](references/rewrite-guide.md)：改写三主线、工作流、**五章分场景 before/after 示例**、自检清单与参考线（唯一人读策略文件）。
- `references/ai-writing-patterns.md`：AI 写作特征补充说明。
- `references/ai-disclosure-templates.toml`：AI 使用声明模板（`string.Template` `$占位符`；学校有特殊措辞时可复制一份自定义并用 `--templates` 传入）。
- 输出契约细节见 [`docs/usage-and-schema.md`](docs/usage-and-schema.md)；句长 CV 说明见 `docs/cv-report.md`。
- 知网 2026 年 1 月 4.0 / 10 月 V4.5 升级的时间线、官方回应与传言辨析见 [`docs/cnki-2026-aigc-updates.md`](docs/cnki-2026-aigc-updates.md)。

### 语义评审与留痕脚本

- `scripts/semantic_review.py`：语义评审层（prepare 评审包 / apply 合并 / call 可选 OpenAI 兼容 API；默认由宿主 LLM 手工评审）。
- `scripts/docx_redline.py`：`.docx` 文本提取与重建、调用内嵌 `docx-trackdiff` 生成修订稿并自检、串联 `process_revision`。
- `scripts/vendor/docx_trackdiff/`：内嵌的上游 `docx-trackdiff` v1.0.0（保留其 `LICENSE` 与 `NOTICE.md`）。
- `scripts/revision_log.py`：JSONL 追加留痕（哈希、改动幅度、事实校验结果）、Markdown 汇总报告与 `process_revision`。
- `scripts/ai_disclosure.py`：模板渲染器 + 扁平 `key: value` 配置读取（可读取姐妹项目 `school-format.yaml` 顶层标量键）+ JSONL 汇总。
- `evals/run_evals.py`：公开评测门禁（不误伤、模板分离度、保真回归），随 CI 运行。

### 姐妹项目（外部链接，不重复维护）

- 行文落笔习惯：`https://github.com/stephenlzc/MBA-thesis-writing-guidance/blob/main/references/prose.md`
- 分章写作规范：`https://github.com/stephenlzc/MBA-thesis-writing-guidance/tree/main/references/chapters`
- 十条写作原则与 AI 使用边界：`https://github.com/stephenlzc/MBA-thesis-writing-guidance/blob/main/references/principles.md`、`.../references/ai-use.md`

## 许可证（MITNC-1.1 / No Capture）

自 v2.0.0 起本 Skill 采用 [`LICENSE`](LICENSE) 中的 **MIT + No Capture License（MITNC-1.1，`SPDX-License-Identifier: LicenseRef-MITNC-1.1`）**，原文与规则见 <https://github.com/the-shop/mitnc/tree/v1.1>。

- `NC` 指 **No Capture**（反 AI 实验室知识圈占），**不是 NonCommercial**：非 Excluded Party 的用户可自由商用、修改与再分发。
- 排除对象是按 §2(a) 条款认定的 Excluded Party（及为其利益运行的爬虫/系统）；**独立用户为自己目的将作品用于其自选的 AI 工具做临时会话推理不受 §2 限制（见 §2(d)）**，但该 AI 服务方不因此获得留存、训练、评估或蒸馏本作品的权利。
- 本许可证属于 Source-Available（非 OSI 开源）。`scripts/vendor/docx_trackdiff/` 为内嵌的上游 MIT 组件，保留其原始 MIT `LICENSE` 与版权声明。v1.5.x 及更早历史版本仍按原 MIT 许可证授权。
