# Humanize MBA Text

[![CI](https://github.com/stephenlzc/humanize-mba-text-skill/actions/workflows/ci.yml/badge.svg)](https://github.com/stephenlzc/humanize-mba-text-skill/actions/workflows/ci.yml)
[![License: MITNC-1.1](https://img.shields.io/badge/License-MITNC--1.1-red.svg)](https://github.com/the-shop/mitnc/blob/v1.1/LICENSE)
[![Python](https://img.shields.io/badge/Python-3.11%2B-blue.svg)](https://www.python.org/)

A detection and expression-rewriting toolkit for **Chinese MBA theses**. It flags template-heavy phrasing, mechanical structures, and AI clichés, and pairs that with a deterministic **fact-preservation gate** so polishing never silently changes numbers, citations, or conclusions.

> **Scope**: this repo changes wording, not judgment. Topic selection, five-chapter structure, evidence chains, and recommendations belong to the sister project [MBA-thesis-writing-guidance](https://github.com/stephenlzc/MBA-thesis-writing-guidance). It does **not** promise to beat CNKI or any other commercial AIGC detector; `ai_score` is an internal rule-density heuristic, not an AIGC probability.

## What Changed in v2.6 — negative-only recalibration (21 reference / 100 tuning / 42 locked validation)

No real positive (AI-written) labels are available, so v2.6 **does not train a black-box classifier and does not treat synthetic text as real positives**. The v2.5 formatting split and thresholds remain **high >= 25 / medium >= 15**; only the weights of noisy rules were recalibrated using 100 high-quality human MBA theses.

- **Frozen split**: 21 original reference theses; 100 tuning theses (32 schools); 42 locked validation theses (15 schools). Group split by school, stratified by source batch, seed 20261228; tuning and validation share no schools. See `evals/human_corpus_split_v26.json`.
- **Weight changes (down-weight only, thresholds unchanged)**: `synonym_loop` 0.55→0.14, `empty_solution_verbs` 0.75→0.38, `fake_precision_decimal` 0.55→0.11, `unsupported_quantification` 0.90→0.45, `exaggerated_emphasis` 0.80→0.48, `uniform_sentence_rhythm` 0.55→0.39, `promotional_language` 0.60→0.42, plus the `uniform_sentence_length` analyzer 1.00→0.40. These rules fired on 57%–100% of the human tuning theses (e.g. AHP matrix decimals were counted as "fake precision"; normal `公司/企业` repetition as synonym looping).
- **Results (same thresholds)**:

| Split | n | v2.5 mean/max | v2.6 mean/max | TNR (score < 25) |
|---|---:|---:|---:|---:|
| Original reference | 21 | 7.34 / 13.5 | **3.82 / 6.0** | 21/21 (Wilson 84.54–100%) |
| Tuning | 100 | 6.58 / 20.8 | **3.69 / 6.2** | 100/100 |
| Locked validation | 42 | 6.38 / 13.2 | **3.55 / 5.9** | **42/42 = 100%** (Wilson **91.62–100%**) |

All three human sets are below the medium threshold 15 under v2.6. The public synthetic stress check still has all 6 template samples >= 25 (min 26.7) and natural samples max 11.1 (mean 2.75); synthetic cases are a sensitivity guardrail, not real positives.
- **Reproduce**: `python3 evals/negative_only_calibration.py` → `evals/human_corpus_calibration_v26.json` (aggregates, weights, rule audit, validation results; no thesis text).
- **Limitations**: without real positives this measures false-positive headroom only, not real-world AI recall; validation is 42 theses, all 2018 MBA/EMBA; cross-year/cross-discipline generalization is untested. `ai_score` is still a local rule heuristic, not a CNKI/Weipu AIGC probability.

## What Changed in v2.5 — initial human-corpus calibration (historical)

v2.5 separated the 14 formatting categories into `format_score` and set the initial high/medium thresholds (25/15) on 21 high-quality human reference theses. Original v2.5 figures are preserved in tag `v2.5.0`; v2.6 recalibrated the weights above with the same thresholds.

## What Changed in v2.4

- **LLM semantic review layer** (`scripts/semantic_review.py`): deterministic rules cannot read meaning. `prepare` selects top content-flagged prose paragraphs (skipping tables/captions/headings) into a review pack with a 5-dimension rubric (`template_tone`, `specificity`, `evidence_support`, `logical_flow`, `author_voice`, each 1–5) and verdict (keep/polish/rewrite). The host LLM fills the review JSON; `apply` validates and merges a `semantic_review` block + Markdown section into the report. Optional `call` subcommand uses any OpenAI-compatible Chat Completions API (`LLM_API_KEY` env).
- `semantic_template_score` = `(template_tone avg - 1)/4 * 100` (0–100, subjective LLM rating — not a detector-platform score).
- 8 semantic-review tests added (184 total at v2.4; 199 total at v2.6).

## What Changed in v2.3

- **Clarified the default deliverable contract**: when a user asks to "remove AI tone / rewrite / polish", the agent MUST deliver the rewritten full text (or a revised file / tracked-changes `.docx`) — a detection report or suggestion list alone is an incomplete task. The Python scripts are detectors only: `--apply` cleans mechanical spacing, it does not rewrite sentences. `SKILL.md` now states this explicitly (检测只是第一步，不是交付).
- Source CLI now prints a reminder after `--apply` that it only fixes spacing and the host Agent performs the actual rewriting.
- 3 contract tests added (176 total).

## What Changed in v2.2

- **Hard mixed-spacing rule**: in Chinese context, spaces are no longer allowed around numbers, English words/abbreviations, citation brackets, figure/table numbers, and statistical operators (`2024 年`→`2024年`, `ZS 公司`→`ZS公司`, `见 [48]`→`见[48]`, `图 1-1`→`图1-1`, `M = 3.263`→`M=3.263`, `p < 0.05`→`p<0.05`). `mixed_spacing` was extended (comma numbers, bracket citations, figure/table numbers, parenthesis boundaries) and a new `stat_symbol_spacing` category (67 categories / 253 regexes) was added. Normal spaces between English words are preserved.
- `feedback_generator.py --apply` whitelist covers both spacing categories safely (fact anchors re-checked before writing). Tests: 173.

## What Changed in v2.1

- **CNKI 2026 timeline corrected & documented**: China's CNKI upgraded AIGC detection to **4.0 on 2026-01-08** (official "text–semantics–logic" three-layer announcement) and again to **V4.5 on 2026-10-24 22:00–10-25 02:00** (notice on CNKI login pages dated 10-23). After the October upgrade, many users reported the same unchanged thesis going from "green" to heavily flagged; on 11-17 CNKI customer service confirmed the algorithm upgrade and said the suspected-AI rate "will be higher" during a "transitional iteration stage", that the result is "for reference only, not the final basis", and that manual review can be requested. See [`docs/cnki-2026-aigc-updates.md`](docs/cnki-2026-aigc-updates.md) for the verified timeline and what is **unverified third-party speculation** (specific dimension counts, 0.5 thresholds, colour bands).
- **New `paragraph_risk` / `paragraph_risk_summary` fields** (schema 2.1): per-paragraph regex rule-density ranking (local heuristic, NOT a CNKI verdict) with `density_score`, top rules, line/char spans and preview. Use it together with the actually red-flagged paragraphs of your official report—global averages can hide a hot paragraph. The Markdown report shows a Top-10 table.
- **Do not over-rewrite on a red result**: after the Oct upgrade even human-written papers (author names, project titles, interview transcripts) were reportedly flagged, and repeated runs fluctuate. Fix only genuinely templated paragraphs, keep your drafts/evidence, and use `docx_redline.py` + `revision_log.py` as supporting material for a manual review.

## What Changed in v2.0

- **One unified engine**: `scripts/detect_ai_patterns.py` runs all 67 TOML regex categories (253 regexes), 5 prose-structure analyzers, and 10 cross-paragraph chain analyzers in a single pass. TOML files are parsed once per process; regexes are precompiled.
- **Consistent scoring and complete `modify_plan`**: TOML `weight` values are actually used; `modify_plan` covers both regex and analyzer issues, so an empty `modify_plan` genuinely means zero remaining matches.
- **Compatibility shims, not competing engines**: `multi_detector.py` and `feedback_generator.py` keep their legacy classes and CLI flags, but delegate to the unified pipeline. Direct invocation (`python3 scripts/multi_detector.py ...`) works from any directory.
- **No more silent "0% low-risk" reports**: `feedback_generator.py` accepts reports from `detect_ai_patterns.py`, `multi_detector.py`, or legacy `--plan` output, and exits non-zero on unrecognized JSON instead of printing a fake 0-issue report.
- **Fact-preservation gate** (`scripts/fact_guard.py`): checks percentages, amounts, years, sample sizes, `[n]` citation markers, author-year citations, figure/table numbers, and negation polarity flips (e.g. "not significant" rewritten as "significant"), while allowing soft edits like "3 aspects" → "several aspects".
- **Safe format auto-fix (`--apply`)**: whitelist-only whitespace fixes, never executes arbitrary regex from JSON, never overwrites the original file, and verifies anchors before writing.
- **Integrated Word Track Changes (`docx-trackdiff`)**: the `docx-trackdiff` v1.0.0 engine is **vendored directly into this repo** (`scripts/vendor/docx_trackdiff/`, upstream MIT license). Users do not need to install `docx-trackdiff` separately—only `lxml` (`pip install lxml`) for `.docx` generation. Every redline runs the official **7 machine checks** (accept-all == NEW, reject-all == OLD, image bytes preserved, unique revision ids); unverified files are deleted automatically.
- **Revision provenance & AI-use disclosure**: appends `revision_log.jsonl` (timestamps, model, sections, SHA256 hashes, change ratio, anchor checks), renders a Markdown audit report, and generates AI-use disclosure drafts from 4 customizable templates (`generic_statement`, `footnote`, `declaration_page`, `unused_statement`) referencing 2026 Chinese university requirements.
- **Evaluation gate (`evals/run_evals.py`)**: runs false-positive checks on natural academic prose, template-separation checks, and fact-fidelity regression cases in CI.
- **Slimmer, de-duplicated docs**: local five-chapter guides and duplicate strategy files were merged into `references/rewrite-guide.md` and cross-linked to the sister repo's chapters.

## Install & Skill Setup

Requires **Python 3.11+** (standard library `tomllib`). Detection, fact-guard, logging, and disclosure features have **zero third-party dependencies**. Only Word `.docx` redline generation needs `lxml` (`pip install lxml`).

```bash
git clone https://github.com/stephenlzc/humanize-mba-text-skill.git
cd humanize-mba-text-skill

# Expose as an Agent Skill named `humanize-mba-text`
mkdir -p ~/.agents/skills
ln -sfn "$PWD" ~/.agents/skills/humanize-mba-text
```

## Quick Start

All commands run from any working directory.

```bash
# 1. Unified detection (JSON + Markdown)
python3 scripts/detect_ai_patterns.py input.txt --output report.json
python3 scripts/detect_ai_patterns.py input.txt --format markdown --output report.md

# 2. Human-readable feedback
python3 scripts/feedback_generator.py report.json --text input.txt --output feedback.md

# Optional: safe whitespace-only auto-fix -> writes input_fixed.txt, never touches input.txt
python3 scripts/feedback_generator.py report.json --text input.txt --apply

# 3. Fact-preservation gate after rewriting (use --strict to exit 1 on failure)
python3 scripts/fact_guard.py --original before.txt --revised after.txt --strict --json fact_report.json

# Compatibility entry point (delegates to the same engine)
python3 scripts/multi_detector.py input.txt --format json -o det.json
python3 scripts/feedback_generator.py det.json --text input.txt -o feedback.md

# Integrated Word Track Changes (.docx) — vendored docx-trackdiff, no separate tool needed
python3 scripts/docx_redline.py redline \
  --old draft.docx --revised revised.docx -o revised_tracked.docx \
  --log revision_log.jsonl --markdown trace.md --disclosure-out disclosure.md \
  --model "your-model-name" --school "University Name"

# Or extract text -> edit to revised.txt -> generate tracked .docx from text
python3 scripts/docx_redline.py extract draft.docx -o draft.txt
python3 scripts/docx_redline.py redline --old draft.docx --revised revised.txt -o tracked.docx --strict

# Plain-text provenance logging + disclosure draft (fact_guard runs automatically)
python3 scripts/revision_log.py --original before.txt --revised after.txt \
  --log revision_log.jsonl --markdown trace.md --disclosure-out disclosure.md \
  --template generic_statement --model "your-model-name"
```

## Workflow for an Agent

1. Run `detect_ai_patterns.py` and consume `high_risk_annotations` (sentence-level findings with phrase hints and before/after examples).
2. Rewrite only flagged or genuinely mechanical sentences following `references/rewrite-guide.md`. Never invent numbers, citations, or interviews; keep an academic register (no forced colloquialisms).
3. Run `fact_guard.py` to verify 100% hard-anchor preservation and zero fabricated numbers.
4. Re-run detection until `modify_plan` is empty, and have the author review and disclose AI assistance per university policy.

## Repository Layout

- `SKILL.md` — concise skill manifest and execution rules for agents
- `references/rewrite-guide.md` — single human/agent rewrite guide (principles, chapter examples, checklist)
- `references/rules/` — TOML regex categories, chapter patterns, and shared word lists (loaded by code)
- `scripts/` — `detect_ai_patterns.py` (core), `multi_detector.py` and `feedback_generator.py` (compat layers), `fact_guard.py`, `revision_log.py`, `ai_disclosure.py`, `docx_redline.py`, `vendor/docx_trackdiff/`
- `references/ai-disclosure-templates.toml` — disclosure templates (override with `--templates`)
- `docs/usage-and-schema.md` — unified JSON schema, scoring notes, and safety boundaries (Chinese)
- `evals/` — public evaluation cases, the v2.6 split/calibration scripts and aggregate JSON (`human_corpus_split_v26.json`, `human_corpus_calibration_v26.json`), plus `negative_only_calibration.py`
- `tests/` — public unit and integration tests (private corpus tests are gitignored and never shipped; the public human-corpus calibration script and aggregate JSON are shipped)

## Tests, Evals & CI

```bash
python3 -m unittest discover -s tests
python3 evals/run_evals.py
```

GitHub Actions installs `lxml`, runs all unit/integration tests (including image-byte preservation and 7-check redline verification), runs the evaluation gate, and runs a clean-directory CLI smoke test on Python 3.11 and 3.13.

## License

Starting with **v2.0.0**, this repository is licensed under the official **[MIT + No Capture License (MITNC-1.1)](https://github.com/the-shop/mitnc/blob/v1.1/LICENSE)** (`SPDX-License-Identifier: LicenseRef-MITNC-1.1`; full text in [`LICENSE`](LICENSE), canonical source: [the-shop/mitnc](https://github.com/the-shop/mitnc)).

Key notes (the English text in `LICENSE` governs):

- **NC = No Capture, NOT NonCommercial.** Commercial use, forks, and resale remain free for everyone who is not an Excluded Party.
- **Excluded Parties are specific AI labs by conduct**, not ordinary users. Under §2(d), independent non-Excluded users may use the Work with their chosen third-party AI services for their own ephemeral session-scoped inference (the AI service itself gains no right to retain, train on, evaluate, or distill the Work).
- **Source-Available, not OSI Open Source.** GitHub displays it as `Other`, which is expected.
- **Upstream MIT notice preserved:** the vendored engine in `scripts/vendor/docx_trackdiff/` remains under its original [MIT License](scripts/vendor/docx_trackdiff/LICENSE) (see [NOTICE.md](scripts/vendor/docx_trackdiff/NOTICE.md)).
- **Prior versions unchanged:** releases up to `v1.5.x` (tags `v1.5.0`, `v1.5.1`, etc.) remain under their original MIT license.
