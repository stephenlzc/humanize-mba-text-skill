# Semantic Chain Analyzers — Coordination Spec (dimensions 3, 4, 5)

The existing regex categories under `structure.toml`, `content.toml`, `evidence.toml`
already catch **individual** template phrases ("一是...二是...三是", "至关重要", "问卷显示").
What's missing is the **chain** layer:

- AI tends to repeat the same template across multiple paragraphs in a row.
- Causal/numerical claims need a **co-located evidence source** in the same
  paragraph or the previous one.
- Problems listed in chapter 3 should be **traceable to** recommendations in
  chapter 5 — generic fillers fail that trace.

This module adds 10 chain analyzers that run alongside the existing prose
analyzers. Each analyzer consumes the same regex rule document the rest of the
engine uses (`iter_regex_categories`) and emits chain-level `AnalyzerIssue`s.

## Ten new analyzers

| Dimension | Analyzer ID | Trigger | Severity |
|---|---|---|---|
| 3 | `chain_three_part_rule` | 3+ consecutive paragraphs all use 三段式 structure | medium / high |
| 3 | `chain_author_listing` | 4+ author-attribution patterns in one chapter | medium |
| 3 | `chain_method_name` | 2+ different method names piled without per-method details | medium |
| 3 | `chain_abstract_template` | abstract paragraph hits all 3 abstract template phrases | medium |
| 3 | `chain_conclusion_echo` | conclusion paragraph(s) echo abstract phrases with no new findings | low / medium |
| 4 | `chain_vague_problem_statement` | 2+ vague-problem statements across document, no metrics nearby | medium |
| 4 | `chain_unsupported_quantification` | 2+ numbers/percentages without source markers within 80 chars | high |
| 4 | `chain_macro_narrative` | 3+ grand-narrative phrases within 1000 chars | medium |
| 5 | `evidence_chain_completeness` | any number/percentage/ranking claim without method/source/N marker | high |
| 5 | `cross_section_problem_trace` | problems in chapter 3 vs recommendations in chapter 5 — keyword overlap < 30% | high |

## File layout

- `scripts/analyzers/_regex_categories.py` — reuses `iter_regex_categories`, returns
  `(category_id, line, span, content)` for hits.
- `scripts/analyzers/semantic_chain.py` — the 10 analyzers, public surface
  identical to prose analyzers (`analyze(text) -> AnalyzerReport`).
- `scripts/analyzers/rewrite_planner.py` — turns `AnalyzerIssue` lists into
  structured modify plans (location + recommended skeleton per issue).
- `scripts/analyzers/__init__.py` — re-export `run_semantic_chain_analyzers`,
  `build_modify_plan`.
- `scripts/detect_ai_patterns.py` — append chain issues into the report the same
  way prose issues already flow in.

## Tests

- `tests/test_analyzer_semantic_chain.py` — 10 unit tests, one per analyzer.
- `tests/test_rewrite_planner.py` — verifies the modify plan structure.
- `tests/test_e2e_semantic_chain.py` — end-to-end verify the public pipeline
  surfaces all 10 chain types and that `build_modify_plan` is reachable from
  `AIPatternDetector.generate_report`.

## Definition of Done

1. Each new analyzer has ≥1 unit test that fails for the wrong severity and
   passes for the right one.
2. `python3 -m unittest discover -s tests` remains all green.
3. `AIPatternDetector.generate_report` returns issues that contain at least one
   chain-id, and the report's "modify_plan" key contains ≥1 entry on a
   deliberately template-heavy fixture.
4. No secrets, no source-leak in shipped files.
