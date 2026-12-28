# Humanize MBA Text — 中文 MBA 论文去模板腔与表达优化

[![CI](https://github.com/stephenlzc/humanize-mba-text-skill/actions/workflows/ci.yml/badge.svg)](https://github.com/stephenlzc/humanize-mba-text-skill/actions/workflows/ci.yml)
[![License: MITNC-1.1](https://img.shields.io/badge/License-MITNC--1.1-red.svg)](https://github.com/the-shop/mitnc/blob/v1.1/LICENSE)
[![Python](https://img.shields.io/badge/Python-3.11%2B-blue.svg)](https://www.python.org/)

面向中国 MBA / EMBA 毕业论文的**表达层优化**工具：定位并改写文本里的模板腔、AI 套话与机械结构，同时用确定性脚本守住底线——**数字不能改、文献引用不能丢、否定结论不能反转**。

> **一句话定位**：本仓库**改说法，不改判断**。选题、五章结构、证据链与对策质量交给姐妹项目 [MBA-thesis-writing-guidance](https://github.com/stephenlzc/MBA-thesis-writing-guidance)，两者配套使用最顺。

---

## v2.6 新增：阴性单侧重标定（21 参考 / 100 调参 / 42 锁定验证）

没有真实阳性（AI 生成）标注可用，所以 v2.6 **不训练黑盒分类器，也不把合成样本当真实阳性**。保留 v2.5 的「格式分独立」与阈值 **high ≥ 25 / medium ≥ 15**，只根据 100 篇高质量人类 MBA 论文的误报归因做权重校准；另有 21 篇原始参考集与 42 篇锁定验证集。

- **数据划分**：21 篇原始参考集固定参考；100 篇调参集（32 校）与 42 篇验证集（15 校）按学校整组切分、按两个来源批次分层，seed=20261228；调参/验证学校完全不重叠。划分固定在 `evals/human_corpus_split_v26.json`。
- **权重调整**（只降不升，阈值不变）：

  | 规则/分析器 | v2.5 权重 | v2.6 权重 |
  |---|---:|---:|
  | `synonym_loop` | 0.55 | 0.14 |
  | `empty_solution_verbs` | 0.75 | 0.38 |
  | `fake_precision_decimal` | 0.55 | 0.11 |
  | `unsupported_quantification` | 0.90 | 0.45 |
  | `exaggerated_emphasis` | 0.80 | 0.48 |
  | `uniform_sentence_rhythm` | 0.55 | 0.39 |
  | `promotional_language` | 0.60 | 0.42 |
  | `uniform_sentence_length`（结构分析器） | 1.00 | 0.40 |

  这些规则在 100 篇人类调参论文中分别命中 57%–100% 的论文；例如 `fake_precision_decimal` 把 AHP 判断矩阵里的小数也计为「伪精确」，`synonym_loop` 把正常的「公司/企业」重复当作换词循环。其余规则权重不变。
- **结果（同一套阈值，不改分界）**：

  | 集合 | n | 调参前均值/最高 | v2.6 均值/最高 | TNR（<25） |
  |---|---:|---:|---:|---:|
  | 原始参考集 | 21 | 7.34 / 13.5 | **3.82 / 6.0** | 21/21（Wilson 84.54–100%） |
  | 调参集 | 100 | 6.58 / 20.8 | **3.69 / 6.2** | 100/100 |
  | 锁定验证集 | 42 | 6.38 / 13.2 | **3.55 / 5.9** | **42/42 = 100%**（Wilson **91.62–100%**） |

  三组人类论文在 v2.6 下全部低于 medium 阈值 15。同时公开合成的模板样本仍为 6/6 ≥ 25（最低 26.7），自然合成段最高 11.1（均值 2.75）——合成样本只用于敏感性压力检查，不是真实阳性。
- **复现**：`python3 evals/negative_only_calibration.py` → `evals/human_corpus_calibration_v26.json`（只输出聚合分数、权重、调参集规则表与验证结果，不含正文；本地语料在 `.gitignore` 中）。
- **局限**：没有真实 AI 阳性，只能说明**人类误报余量**变大，不能估计真实 AI 检出率；验证集只有 42 篇、均为 2018 年 MBA/EMBA，跨年代/学科泛化仍未验证。`ai_score` 仍是本地规则启发式，不是知网/维普的 AIGC 概率。

```bash
python3 evals/negative_only_calibration.py   # 21 参考 + 100 调参 + 42 锁定验证（v2.6）
python3 evals/run_evals.py                   # 公开评测门禁（分离度 + 保真）
```

## v2.5 基础：格式分分离（历史）

v2.5 首次把 `formatting` 组（`mixed_spacing`、`stat_symbol_spacing` 等 14 类）从 `ai_score` 拆出，单独计入 `format_score`，并用最初的 21 篇高质量人类论文确定阈值 25/15。v2.5 发布时的原始数字见 tag `v2.5.0`；v2.6 在此基础上重新标定了上表权重，阈值保持不变。

## v2.4 新增：语义评审（LLM 层）

规则引擎擅长定位模板词、句长/结构规律和跨段模式，但**读不懂语义**——判断不了「这段到底空不空泛、因果是否成立、证据够不够支撑结论」。v2.4 增加 `scripts/semantic_review.py`：

- **默认路径（宿主 LLM，无需 API Key）**：`prepare` 从检测报告中挑出内容类规则密度最高、可读的散文段落（自动剔除表格/图注/标题碎片，默认 Top 12）→ 宿主 LLM 按 rubric 给 5 个维度打 1–5 分（`template_tone` / `specificity` / `evidence_support` / `logical_flow` / `author_voice`）并给 verdict（keep/polish/rewrite）和理由 → `apply` 校验后合并进 `semantic_review` 区块与 Markdown。
- **可选路径（OpenAI 兼容 API）**：`call` 子命令可用 `LLM_API_KEY`/`DEEPSEEK_API_KEY` 自动评审（可在任意服务商模型上跑）。
- `semantic_template_score` 是 LLM 主观语义评分（0–100），不是任何官方检测平台结果；不要把未脱敏的企业内部材料发给外部 API。

```bash
python3 scripts/semantic_review.py prepare --report report.json --text input.txt \
    --out semantic_review_pack.json --result-template semantic_review_result.json --top 12
# 宿主 LLM 按 pack 中 rubric 填写 semantic_review_result.json
python3 scripts/semantic_review.py apply --report report.json --review semantic_review_result.json \
    --pack semantic_review_pack.json --out report_with_semantic.json --out-md report_with_semantic.md
```

## 为什么做 v2.0 / v2.1：从「换词降 AI 率」转向「自然表达 + 事实保真 + 合规留痕」

- **知网 AIGC 检测 2026 年连升两版，10 月 V4.5 让很多原先「绿」的稿子变「红」**：2026-01-08 官方的 4.0 升级提出「文本—语义—逻辑」三层识别，并称强化了对「非实质性表达变换」的抗干扰（[知网官方公告](http://mp.weixin.qq.com/s?__biz=MzAwMTI4NTE0OA==&mid=2247551121&idx=1&sn=871dd9b956c24848f9fa7f000bf218e7)）；**2026-10-24 22:00 至 10-25 02:00 又进行了 V4.5 版技术升级**（知网登录页 10-23 预告）。澎湃新闻 11 月报道多篇一字未改的论文在 10 月 24 日后由「没事」变为大面积标红；知网客服 11-17 回应称「升级后检测的（AI）疑似率会更高，目前属于版本迭代的过渡阶段」，并强调疑似率「仅作参考，不能作为判定论文由 AI 生成的最终依据」，有异议可申请人工复核。同期媒体实测还发现，纯人工论文、作者姓名、项目名称、录音转写也会被误标，同一文稿多次检测结果还会波动。**时间线、官方/媒体/传言的区别见 [`docs/cnki-2026-aigc-updates.md`](docs/cnki-2026-aigc-updates.md)。**
- **换同义词式改写正在失效**：从 1 月 4.0 到 10 月 V4.5，方向都是看结构、语义与行文一致性，而不是数几个「赋能/抓手」。单纯拿替换词表洗一遍，既容易把文章改坏，也难有稳定效果。
- **高校要的是透明与可追溯**：2026 年 5 月《规范研究生学位论文与实践成果中人工智能工具使用指南》发布后，多所高校陆续要求提交《AI 工具使用声明》、脚注披露工具使用环节，或保存提示词、修改痕迹与多版本记录（[中国教育和科研计算机网报道](https://cernet.edu.cn/info/focus/rd_xin_wen/202610/t20261029_2788123.shtml)）。
- **因此本 Skill 不承诺「包过任何 AIGC 检测」**。`ai_score` 只是内部规则密度参考分（0–100），不代表知网、维普或任何第三方系统的检测结果。它帮你把话写得像具体业务现场的人写的，并确保事实不被润色带跑、修改过程说得清楚。
- **遇到「原来绿、现在红」不要慌**：先核对检测日期/版本与本校当批次要求，优先看官方报告里**哪几段**被标红，而不是只盯总百分比；规范、通顺的学术文字和固定信息本身就可能被误判，别把自然段落越改越差，更不要用隐藏字符或代降服务。详见 [`docs/cnki-2026-aigc-updates.md`](docs/cnki-2026-aigc-updates.md)。

---

## 特性一览

- **统一检测引擎**（`scripts/detect_ai_patterns.py`）：67 类 TOML 正则规则（253 条正则）+ 5 个散文结构分析器（段落级句长 CV、段长 CV、段首末模板、结构均一性、章节章法）+ 10 个跨段模板/链式统计 + 按句聚合的 `high_risk_annotations` + **段落级规则密度排行 `paragraph_risk`**（v2.1）。一次扫描，一处出结果。
- **一致的评分与计划**：TOML 的 `weight` 真正参与打分；`modify_plan` 覆盖全部正则与分析器问题（`modify_plan` 清空即没有剩余命中）。v2.6 起 `ai_score` 只统计非格式类规则、按 100 篇人类调参论文与 42 篇锁定验证集做阴性权重校准（阈值保持 25/15），格式类单列 `format_score`。
- **事实锚点保真门**（`scripts/fact_guard.py`）：改写前后比对百分比、金额、年份、样本量、文献标号 `[12]`、作者-年份引用、图表编号与关键否定结论（如「未通过」被改成「通过」）；区分硬锚点与「三个方面」这类软计数，减少误报。
- **安全格式自动修复**（`feedback_generator.py --apply`）：白名单机制只清理多余空白，不执行外部 JSON 传来的任意正则，绝不覆盖原稿。v2.2 起覆盖中英数字混排、方括号引用、图表编号、全角括号边界，以及统计符号 `M = 3.263`→`M=3.263`、`p < 0.05`→`p<0.05`、`N = 120`→`N=120`（纯英文单词间空格保留）。
- **Word 原生修订稿（深度集成 `docx-trackdiff`）**：本仓库直接内嵌了 [`docx-trackdiff`](https://github.com/stephenlzc/docx-trackdiff) v1.0.0 引擎（`scripts/vendor/docx_trackdiff/`，MIT 协议），生成真正的 `<w:ins>`/`<w:del>` 修订痕迹并自动开启 Word「修订模式」。每次生成后自动跑官方 **7 项机器自检**（接受全部修订=新稿、拒绝全部修订=原稿、图片字节无损等），未通过自动删文件报错。
- **改写留痕与 AI 使用声明**：自动追加 `revision_log.jsonl`（时间、模型、用途、章节、SHA256、改动幅度、锚点校验结果），渲染 Markdown 留痕报告，并按学校常见要求生成《AI 工具使用声明》或简短脚注草稿（内置 4 套可自定义模板）。
- **与姐妹项目分工清晰**：五章写作课、选题闸门、理论菜单不在本仓库重复维护，统一链接到 [`MBA-thesis-writing-guidance`](https://github.com/stephenlzc/MBA-thesis-writing-guidance)。
- **测试与公开评测门禁**：199 项单元/集成测试 + 独立评测门禁 `evals/run_evals.py`（不误伤自然写作、模板分离度、保真回归），在 GitHub Actions Python 3.11 / 3.13 上运行。

---

## 安装与作为 Skill 加载

### 1. 克隆仓库

要求 **Python ≥ 3.11**（使用标准库 `tomllib`）。文本检测、事实保真、留痕与声明生成功能**不需要安装任何第三方包**。只有生成 **Word 修订稿 `.docx`** 时需要 `lxml`（内嵌的 `docx-trackdiff` 引擎依赖它，无需再装 `docx-trackdiff` 本身）：

```bash
# 仅在需要生成 Word 修订稿时执行
python3 -m pip install lxml
```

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

报告里重点看四个字段：

- `paragraph_risk` / `paragraph_risk_summary`（v2.1 新增）：**段落级规则密度排行**。媒体报道 2026-10-24 知网升级 V4.5 后检测更敏感、可能按段标红，总率低不代表某一段安全。按 `density_score` 从高到低（Markdown 报告给出 Top 10 表格）优先复核高密度段；同时对照官方送检报告里真正标红的段落。它是本地规则命中密度，**不是**知网按段结果。
- `high_risk_annotations`：**按句聚合**的高风险句子列表，附触发规则、短语替换建议与示例改写对。适合直接交给大模型逐句改说法。
- `modify_plan`：按严重程度（high → medium → low）排序的改写清单，包含模板方向与参考示例。正则和分析器问题都在里面。
- `matches`：逐条命中的原始列表，带真实 `line_number` 和 `char_start/char_end`。

### 2. 让 Agent 直接帮你改写（推荐用法）

**注意：Python 脚本只做检测定位，不会自动改写句式。** 直接跑 `detect_ai_patterns.py` 得到的是报告和建议；`feedback_generator.py --apply` 只清理空格等机械格式，不改措辞（这是为了避免自动删词把论文改坏）。真正的「改说法」由宿主 Agent（Claude Code / Codex / DSH 等）按报告逐句完成，并由 `fact_guard.py` 校验。

所以最省事的用法是直接对 Agent 说：

> 「帮我把这篇论文（文件路径：xxx.docx / xxx.txt）的 AI 腔去掉，改完把全文给我；数字、引用、图表编号不能变。」

Agent 会被 `SKILL.md` 的默认交付契约要求：检测 → **逐句改写** → 交付改写后的完整正文/修订稿 → `fact_guard.py` 保真校验 → 再检测确认改善 → 汇报前后对比。**只交检测报告不算完成任务。**

### 3. 生成可读的修改建议（或做安全格式清理）

```bash
# 直接吃第 1 步的 report.json
python3 scripts/feedback_generator.py report.json --text input.txt --output feedback.md

# 自动修复中英文间多余空格等纯格式问题：另存 input_fixed.txt，不动原稿
python3 scripts/feedback_generator.py report.json --text input.txt --apply
```

安全说明：`--apply` 只执行内置白名单空白规则，**不会**拿 JSON 里的自定义正则去删词；找不到对应字段或传了不认识的 JSON 时，会报错并以退出码 `2` 结束，绝不静默输出「0% 低风险」。

### 4. 兼容入口 `multi_detector.py`

如果你习惯用 `multi_detector.py`（或旧脚本调用它的类），它现在走同一个统一引擎，可以直接跑：

```bash
python3 scripts/multi_detector.py input.txt -o report.md
python3 scripts/multi_detector.py input.txt --format json -o det.json --plan plan.json
python3 scripts/feedback_generator.py det.json --text input.txt -o feedback.md
python3 scripts/feedback_generator.py plan.json --text input.txt -o feedback_from_plan.md
```

上面四种 JSON 文件都可以互相喂给 `feedback_generator.py`，分数口径完全一致（`humanization_score = 1 - final_probability`）。

### 5. 改写后的必做一步：事实保真校验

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

### 6. Word 原生修订稿（内置 `docx-trackdiff`，无需另装）

它把 `docx-trackdiff` 直接集成在本仓库里（`scripts/vendor/docx_trackdiff/`），一条命令完成：**生成修订稿 → 7 项自检 → 事实保真校验 → 写留痕日志 → 出声明草稿**。

**方式 A（最推荐，格式零损失）**：你或导师直接在 Word / WPS 里改完保存为 `revised.docx`（学校模板的样式、表格、图片都在），然后做对比：

```bash
python3 scripts/docx_redline.py redline \
  --old draft.docx --revised revised.docx -o revised_tracked.docx \
  --log revision_log.jsonl --markdown 留痕报告.md --disclosure-out 使用声明草稿.md \
  --model "你实际使用的模型名" --school "XX大学" --author-name "张三"
```

**方式 B（Agent 只产出文本时）**：从 `draft.docx` 提取段落给 Agent 改，再把改后的 `revised.txt` 变成 Word 修订稿：

```bash
python3 scripts/docx_redline.py extract draft.docx -o draft.txt
# 让 Agent 基于 draft.txt 另存改写稿 revised.txt（不要覆盖 draft.txt）
python3 scripts/docx_redline.py redline \
  --old draft.docx --revised revised.txt -o revised_tracked.docx \
  --log revision_log.jsonl --markdown 留痕报告.md --disclosure-out 使用声明草稿.md --strict
```

- `--strict` 的语义：Word 修订稿仍然会忠实生成（它如实记录你给它的新文本），但**事实锚点校验失败时进程返回退出码 `1`**，方便自动流水线拦截。
- 如果内置自检（7 项）本身不通过，程序会**直接删除生成的 `.docx` 并报错退出（退出码 2）**，不会把坏文件交给你。
- 打开输出的 `revised_tracked.docx` → Word「审阅」→「所有标记」，可逐条接受或拒绝修订；「拒绝所有修订」能还原原稿与原图。

### 7. 纯文本改写的留痕与声明

没有 `.docx` 时，用 `revision_log.py` 一次完成事实校验与留痕披露文件：

```bash
python3 scripts/revision_log.py \
  --original before.txt --revised after.txt \
  --log revision_log.jsonl --markdown 留痕报告.md --disclosure-out 使用声明草稿.md \
  --template generic_statement --model "kimi-k3.2-flash" --school "XX大学" --section "第3章"
```

以后想基于累计的日志重新导出声明或报告，不必再加新记录：

```bash
python3 scripts/ai_disclosure.py --list-templates
python3 scripts/ai_disclosure.py --template declaration_page --log revision_log.jsonl \
  --school "XX大学" --author "张三" -o 声明.md

# 也可传入姐妹项目的 school-format.yaml（只读取顶层 school/author/model 标量键）
python3 scripts/ai_disclosure.py --template generic_statement --config school-format.yaml -o 声明.md
```

内置 4 套声明模板（都在 `references/ai-disclosure-templates.toml`，可自行增改学校专用措辞后通过 `--templates` 传入）：

| 模板 id | 适用场景 |
|---|---|
| `generic_statement` | 通用《使用人工智能工具情况说明》结构完整版（工具/开发者/版本/日期/环节/过程/核验） |
| `footnote` | 脚注或致谢处的一句话简短披露 |
| `declaration_page` | 单独成页声明版（含使用明细表、承诺条款与签名栏） |
| `unused_statement` | 未使用声明参考版（**仅限确实未使用 AI 时**，模板自带防误签警示） |

> 这些模板是起草参考，不是学校官方表格；正式提交前请对照本校研究生院最新通知核对格式。若日志中存在未通过的锚点校验，生成的声明里会主动标出 `⚠️` 提醒先修正，不会替你掩盖问题。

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
5. **生成留痕与修订稿**：用 `docx_redline.py redline`（Word 稿件）或 `revision_log.py`（纯文本）记录 `revision_log.jsonl`，按需要输出声明草稿；如实填写 `--model` 与 `--section`。
6. **复检与人工确认**：再跑一次 `detect_ai_patterns.py` 确认 `modify_plan` 清空；由作者本人通读定稿，并按学校规定披露 AI 使用情况。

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
│   ├── cnki-2026-aigc-updates.md    # 知网 2026 年 1 月 4.0 / 10 月 V4.5 升级时间线与来源
│   ├── usage-and-schema.md          # v2.6 统一 JSON 契约、阴性校准评分口径与安全边界
│   ├── cv-report.md                 # 句长 CV 报告说明
│   └── semantic-chain-analyzers.md  # 跨段链式分析器设计说明
├── references/
│   ├── rewrite-guide.md             # 唯一人读改写策略：三主线、五章示例、自检清单
│   ├── ai-writing-patterns.md       # AI 写作特征补充说明
│   ├── ai-disclosure-templates.toml # AI 使用声明模板（可用 --templates 自定义覆盖）
│   ├── chinese-paper-humanization-rules.toml  # 规则加载入口（指向 rules/）
│   └── rules/
│       ├── index.toml               # 渐进式规则索引
│       ├── chapter-categories.toml  # 章节类型识别规则
│       ├── metrics.toml             # 连接词/第一人称/并列词表
│       └── categories/*.toml        # 6 个规则文件，共 67 类正则规则
├── scripts/
│   ├── rule_loader.py               # TOML 加载（进程内缓存）
│   ├── detect_ai_patterns.py        # 主检测器：统一管线 + CLI 主入口
│   ├── semantic_review.py           # 语义评审层（LLM：prepare / apply / call）
│   ├── multi_detector.py            # 统一引擎的兼容封装（旧类名/CLI 可用）
│   ├── feedback_generator.py        # 修改建议报告与白名单安全格式修复
│   ├── fact_guard.py                # 事实锚点保真门
│   ├── revision_log.py              # JSONL 改写留痕 + 报告/声明编排
│   ├── ai_disclosure.py             # AI 使用声明生成器（4 套模板，读日志自动汇总）
│   ├── docx_redline.py              # Word 修订稿一体化 CLI（提取/红线/自检/留痕）
│   ├── vendor/docx_trackdiff/       # 内嵌 docx-trackdiff v1.0.0 引擎（保留 MIT LICENSE 与 NOTICE）
│   ├── detect_compare.py            # 改写前后句长 CV 对比报告
│   └── analyzers/                   # 散文统计、跨段统计、按句聚合与改写计划
├── evals/
│   ├── cases.json                   # 公开评测样本（原创合成文本，不含知网版权段落）
│   ├── run_evals.py                 # 不误伤、分离度与保真回归评测门禁
│   ├── human_corpus_calibration.py  # 高质量人类论文校准脚本（读本地语料，只输出聚合 JSON）
│   ├── human_corpus_calibration.json # 原始 21 篇参考集复核（v2.6 权重下）
│   ├── human_corpus_split_v26.json   # v2.6 冻结划分：21 参考 / 100 调参 / 42 验证
│   ├── negative_only_calibration.py  # v2.6 阴性单侧校准脚本
│   └── human_corpus_calibration_v26.json # v2.6 权重变更、规则归因与锁定验证结果
└── tests/                           # 公开单元/集成/契约测试（私有语料测试除外）
```

> 仓库不包含 `human-writing-paper/`（真实学位论文语料）、`AI_artifact_detection/` 及调用外部 LLM 生成样本的脚本；语料目录被 `.gitignore` 明确排除，从未进入公开仓库历史。v2.5 起公开提交人类语料校准脚本与**不含正文**的聚合校准 JSON；v2.6 新增冻结划分与阴性单侧校准证据。

---

## 运行测试与评测

```bash
python3 -m unittest discover -s tests
python3 evals/run_evals.py
```

除 `docx` 红线集成测试在缺 `lxml` 时自动跳过外，核心测试只依赖标准库。CI 会在 Python 3.11 和 3.13 上安装 `lxml`、跑完整测试套件（含图片字节保留与 7 项红线自检）、跑 `evals/run_evals.py` 评测门禁，并在干净临时目录下跑全部文档命令的冒烟测试。

## 学术诚信与合规说明

- 本工具只做语言与表达层面的辅助，不生成参考文献，不替代作者的实证工作、访谈和判断。
- 涉及企业内部数据请先取得授权并脱敏，遵守学校关于数据安全与保密的要求。
- 是否可以使用 AI 辅助润色、需要怎样标注，请以本校研究生院最新规定为准，并保留好你的原稿与修改记录。

## 许可证

自 **v2.0.0** 起，本仓库采用 **`the-shop/mitnc` 官方 [MIT + No Capture License (MITNC-1.1)](https://github.com/the-shop/mitnc/blob/v1.1/LICENSE)**（全文见根目录 [`LICENSE`](LICENSE)，`SPDX-License-Identifier: LicenseRef-MITNC-1.1`）。

请特别注意以下几点（细节一律以 [`LICENSE`](LICENSE) 英文原文为准）：

- **`NC` 是 No Capture，不是 NonCommercial**：对非 Excluded Party 的个人、团队与企业，商业使用、修改、二次分发都是自由的。
- **限制对象不是普通用户**：被排除的是符合 §2(a) 条款行为标准的特定 AI 实验室（Excluded Party）及为其利益运行的爬虫、训练或评测系统。普通独立用户按 §2(d) 为自己目的把文本或代码交给第三方 AI 服务做**临时会话推理**不受此限（AI 服务方本身不得据此留存、训练或评估本作品）。
- **Source-Available（源码可见）而非 OSI 开源**：由于排除了特定主体，它不符合 OSI 开源定义，GitHub 右侧 License 栏会显示为 `Other`，这是该许可证的预期现象。
- **第三方组件许可保留**：`scripts/vendor/docx_trackdiff/` 内嵌自上游 MIT 项目 `docx-trackdiff` v1.0.0，按规范保留其原始 [`LICENSE`](scripts/vendor/docx_trackdiff/LICENSE) 与 [`NOTICE.md`](scripts/vendor/docx_trackdiff/NOTICE.md)。
- **历史版本不变**：v1.5.x 及更早版本（对应 GitHub tag `v1.5.0`、`v1.5.1` 等）仍按发布时的 MIT 许可证授权；变更只对本版本起的新发布生效。
- **平台条款提醒**：发布在 GitHub 等平台上时，平台服务条款授予平台的托管权利不因本许可证而撤销（详见 `the-shop/mitnc` README 的说明）。

---

相关项目：

- [MBA-thesis-writing-guidance](https://github.com/stephenlzc/MBA-thesis-writing-guidance)：MBA 论文选题、结构、证据与行文写作指导（姐妹项目）
- [docx-trackdiff](https://github.com/stephenlzc/docx-trackdiff)：Word 原生修订对比与自检工具（v2.0 已内嵌其引擎）
- [the-shop/mitnc](https://github.com/the-shop/mitnc)：MITNC-1.1 许可证原文与说明
- [humanizer-academic-zh](https://github.com/cangtianhuang/humanizer-academic-zh)：中文学术语感改写参考
