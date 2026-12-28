# v2.6 使用契约与统一 JSON 说明

本文档说明 v2.0 统一后的命令行契约、JSON 字段结构与评分口径。所有命令均经过 `tests/test_unified_pipeline.py` 与 GitHub Actions 实测。

## 1. 为什么收敛到单一管线

v1.x 同时存在 `detect_ai_patterns.py`（592 行）与 `multi_detector.py`（1151 行）两套引擎：

- `ai_score`（0–100）、`final_probability`（0–1）、`humanization_score`（0–1）口径互不一致，甚至同一段文本同时出现「AI 53.2%」和「人类化 90%」；
- `multi_detector.py` 直接以脚本方式运行会因 `sys.path` 缺少项目根目录而报 `ModuleNotFoundError`；
- `feedback_generator.py` 只识别旧版信封格式，把统一报告或 `plan.json` 传进去会静默输出「0.0%、低风险、0 问题」。

v2.0 后：

- 底层只有 `scripts.detect_ai_patterns.AIPatternDetector` 一套引擎；`multi_detector.py` 与 `feedback_generator.py` 保留同名 CLI 与类接口作为兼容层，任何旧调用都能正常工作且与主引擎结果一致。
- TOML 规则在进程内只解析一次（`lru_cache`），正则在初始化时预编译，散文统计与语义链分析在一次报告中只执行一遍。
- 所有 `matches`（含正则与统计/链分析器）都有真实 `line_number`（≥1）与 `char_start` / `char_end` 偏移。

## 2. 统一 JSON 报告结构

`detect_ai_patterns.py -f json` 的输出顶层结构：

| 字段 | 说明 |
| --- | --- |
| `schema_version` | `"2.2"`（v2.5 起；v2.1 为 `"2.1"`，v2.0 为 `"2.0"`） |
| `summary` | `total_issues` / `high_severity` / `medium_severity` / `low_severity` / `detected_chapter` / `ai_score`（0–100 非格式类表达痕迹分）/ `format_score`（排版格式类分，单独计算）/ `ai_score_all_rules`（全部规则含格式类合计，供对照）/ `expression_issue_count` / `format_issue_count` / `risk_level`（`high` ≥25、`medium` 15–24.9、`low` <15，阈值沿用 v2.5）/ `calibration_version`（v2.6 起为 `"2.6.0"`）/ `score_note` |
| `metrics` | `connector_density`、`sentence_length_std`、`sentence_cv`、`paragraph_cv` 及散文/语义链各项计数 |
| `matches` | 全部问题命中列表，每项含 `pattern_name`、`pattern_type`、`line_number`、`content`、`suggestion`、`severity`、`context`、`char_start`、`char_end`、`weight` |
| `high_risk_annotations` | 按句聚合的高风险标注（v1.4 起）：一句一行，附触发规则、短语替换建议与示例改写对，供 LLM 直接逐句消费 |
| `modify_plan` | 覆盖**正则规则与统计/链分析器**的统一改写计划，按严重度排序；**`modify_plan` 为空当且仅当 `matches` 为空** |
| `chapter_specific_advice` | 按章节类型给出的针对性表达建议 |
| `paragraph_risk` | v2.1 新增、v2.5 调整口径：逐段规则密度排行（文档顺序），每项含 `index`、`line_start`、`line_end`、`char_start`、`char_end`、`char_count`、`issue_count`、`high_count`、`density_score`（0–100 本地规则密度）、`density_level`（≥30 high / ≥15 medium / >0 low / 0 none，仅本地自定义分段，不是任何平台阈值）、`top_rules`、`preview`。只统计**非格式类** TOML 正则命中（带精确 char 偏移，formatting 组不计入）；结构/链分析器指标在 `metrics` 中。**不是知网/维普按段判定结果。** |
| `paragraph_risk_summary` | v2.1 新增：`total_paragraphs`、`flagged_paragraphs`、`highest_score`、`note` |
| `cv_report_markdown` | 段落级句长 CV Markdown 片段 |

> **为何加 `paragraph_risk`（v2.1）**：2026-10-24 知网 AIGC 检测 V4.5 升级后，媒体报道大量「原来绿、现在红」的案例，第三方分析称其按段落/句子触发标红——总率是平均数，单段仍可能超标。该字段帮助定位本地规则命中密度最高的段落；完整时间线与官方/传闻辨析见 [`docs/cnki-2026-aigc-updates.md`](cnki-2026-aigc-updates.md)。

`multi_detector.py -f json` 的输出是**超集信封**：除 `fusion_result` 与 `modification_plan`（兼容旧读取方）外，同时包含顶层的 `matches`、`summary`、`modify_plan`，因此可以直接传给 `feedback_generator.py`。`--plan` 写出的也是这份完整信封，不再是不兼容的孤立片段。

### 分数口径（v2.6 阴性校准版）

`ai_score` 是**非格式类**规则命中的**表达痕迹分**：`Σ(severity_base × category_weight)` 按每百字归一化后截断到 0–100，其中 `severity_base` 为 `high=3 / medium=2 / low=1`，`category_weight` 来自 TOML 类别里的 `weight`（v2.6 亦含 1 个结构分析器权重覆盖：`uniform_sentence_length` 为 0.4）。

- **格式类分离（v2.5 起）**：`formatting` 规则组（14 类，含 `mixed_spacing`、`stat_symbol_spacing`、`hyphen_chain`、`title_colon_vertical_list` 等）不计入 `ai_score`，单独计算为 `summary.format_score`；`summary.ai_score_all_rules` 为全部规则（含格式类）合计，供对照。
- **v2.6 阴性单侧重标定（21 参考 / 100 调参 / 42 锁定验证）**：没有真实 AI 阳性样本，不训练黑盒分类器。按学校整组划分（seed=20261228，调参 32 校、验证 15 校，学校不重叠），用 100 篇高质量人类 MBA 论文做逐规则误报归因并下调 8 个高误报项权重：`synonym_loop` 0.55→0.14、`empty_solution_verbs` 0.75→0.38、`fake_precision_decimal` 0.55→0.11、`unsupported_quantification` 0.90→0.45、`exaggerated_emphasis` 0.80→0.48、`uniform_sentence_rhythm` 0.55→0.39、`promotional_language` 0.60→0.42、`uniform_sentence_length` 1.00→0.40。阈值仍为 **high ≥ 25 / medium ≥ 15 / low < 15**。
- **结果**：原始参考集 21 篇均值 7.34→3.82、最高 13.5→6.0；调参集 100 篇均值 6.58→3.69、最高 20.8→6.2；锁定验证集 42 篇均值 6.38→3.55、最高 13.2→5.9。三组人类论文全部低于 medium 阈值 15；验证集 **42/42 = 100%** 低于 high 阈值，**Wilson 95% CI 91.62%–100%**；原始参考集 21/21（Wilson 84.54%–100%）。公开合成压力样本 6/6 模板 ≥ 25（最低 26.7），自然合成段最高 11.1（均值 2.75）。
- **复现**：`python3 evals/negative_only_calibration.py` 输出 `evals/human_corpus_calibration_v26.json`；划分在 `evals/human_corpus_split_v26.json`；`python3 evals/human_corpus_calibration.py` 复核原始 21 篇参考集（当前权重下）。
- **局限**：没有真实阳性标注，只能验证人类误报余量，无法估计真实 AI 检出率；验证集仅 42 篇、均为 2018 年 MBA/EMBA 论文，跨年代/学科泛化未验证。合成样本只作敏感性压力检查，不代表真实阳性分布。

`ai_score` **不是**知网、维普或任何第三方平台的 AIGC 概率，也不承诺任何送检分数。兼容层中的 `final_probability = ai_score / 100`、`humanization_score = 1 - final_probability` 仅是同源数值换算，二者之和恒为 1。

## 3. 自动修复的安全边界

`feedback_generator.py --apply` 的设计原则是「宁可不改，绝不改坏」：

1. **白名单替换**：只执行代码内置的 `mixed_spacing` / `stat_symbol_spacing` 空格清理（中英/数字相邻、方括号引用、图表编号、全角括号边界、统计符号 `M = 3.263`→`M=3.263`、`p < 0.05`→`p<0.05`）与行尾空白压缩，**忽略 JSON 中传入的任何自定义 `pattern` / `replacement`**，永不删除词语；纯英文单词之间的正常空格不受影响；
2. **不覆盖原稿**：无论输入是 `.txt` 还是 `.md`，都写入同目录 `<文件名>_fixed.txt`（修复了 v1.5 中 `replace(".txt", "_fixed.txt")` 对非 `.txt` 文件覆盖原稿的 bug）；
3. **事实锚点复核**：写入前调用 `scripts/fact_guard.py` 比对改写前后的数字、引用、图表号，确认无丢失后才落盘。

## 3.5 语义评审块 `semantic_review`（v2.4，可选）

规则引擎是确定性字符串/统计判断，**不包含语义大模型理解**。v2.4 起可用 `scripts/semantic_review.py` 补一层 LLM 语义评审：

- `prepare`：根据统一报告挑选纯散文段落（剔除图注/表格/标题），生成含 rubric 与 `units` 的评审包 + 待填结果模板；
- `apply`：校验评审结果（每项 5 个 1–5 整数分：`template_tone` / `specificity` / `evidence_support` / `logical_flow` / `author_voice`，`verdict` ∈ keep/polish/rewrite，`reason` 非空）并写入报告 `semantic_review` 块；
- `call`：可选，调用任意 OpenAI 兼容 Chat Completions API 自动评审（API Key 读环境变量，需确认内容可外发）。

`semantic_review` 字段：`reviewer`、`summary`、`averages`（五维均分）、`semantic_template_score`（`(template_tone 均分-1)/4×100`，0–100 主观模板腔分）、`semantic_verdict`（high/medium/low）、`verdict_counts`、`items`（逐段分数/verdict/reason/suggested_rewrite）、`global_findings`、`meta`（如被跳过的段）。**这是 LLM 主观判断，不是检测平台结果，不能作为学术不端认定依据。**

## 4. Word 修订稿与过程留痕产物

- **`scripts/docx_redline.py`**：
  - `extract OLD.docx -o draft.txt`：用标准库读取 `word/document.xml` 的非空 `<w:p>` 文本（忽略 `w:delText`），以空行分隔写出；
  - `redline --old OLD.docx --revised (NEW.docx | revised.txt) -o OUT.docx`：若输入 `.docx` 直接对比；若输入 `.txt` 先用纯标准库生成最小 OOXML `.docx`（含 `word/settings.xml` 等必要部件），再调用内嵌的 `scripts/vendor/docx_trackdiff/compare.py` 生成修订稿，并调用 `verify.py` 做 7 项自检。自检失败会删除 `OUT.docx` 并以退出码 `2` 退出。
- **`revision_log.jsonl` 单条记录字段**：`entry_id`、`timestamp` / `date`、`tool`（name/version/repository）、`model`、`purpose`、`sections`、`hashes`（SHA256）、`metrics`（字符数与 `change_ratio`）、`fact_check`（完整锚点校验结果）、`redline_docx`（修订稿路径与自检通过标记）。
- **`scripts/ai_disclosure.py`**：使用 `string.Template.safe_substitute` 替换 `$占位符`，模板来自 `references/ai-disclosure-templates.toml`。`--log` 传入日志后自动汇总日期区间、模型名、章节列表、平均硬锚点保留率与明细表；若存在失败校验记录，声明草稿会显式输出 `⚠️` 提醒。

## 5. 已知的方法边界

- 正则与规则窗口分析器擅长定位「显性套话、连接词密度、三段式重复、缺来源断言」；名为 `semantic_chain` 的模块本质上仍是跨段规则共现与字面重合度统计，不等于大模型的语义理解。
- 更深层的「这句因果是否成立、这段文献综述有没有真正的对话」，应由宿主大模型按 `references/rewrite-guide.md` 与姐妹项目的判断标准进行评审，脚本负责提供定位与事实校验，不替代判断。v2.4 起的 `scripts/semantic_review.py` 为这类语义判断提供评审包与结果合并。
- **校准局限**：v2.6 的权重用 100 篇调参论文（按学校分组）校准、42 篇学校不重叠的验证集验收；没有真实 AI 阳性样本，不能估计真实检出率。样本均为 2018 年 MBA/EMBA，其他年份/学科可能不同；`ai_score` 不是官方检测平台的 AIGC 概率。
