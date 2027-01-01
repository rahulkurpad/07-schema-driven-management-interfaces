# Artifact index

| Claim class in the paper | Produced by | File |
| --- | --- | --- |
| Corpus counts, chain and single-edit design | `scripts/build_corpus.py` | `data/synthetic/corpus.json`, `manifest.json` |
| Public histories (18 SchemaStore files, 498 commits; compose-spec, 84 commits) | `scripts/fetch_public.py` | `data/public/history/*.jsonl.gz`, `history_plan.json`, `provenance.json` |
| Form outcomes by level, stale records, drift | `scripts/run_experiments.py`, `scripts/analyze.py` | `results/raw_instances.csv.gz`, `summary_correctness.csv`, `summary_drift.csv`, `tests.csv` |
| rjsf comparison and Ajv verdicts | `scripts/run_baseline.py` | `results/raw_baseline_instances.csv.gz`, `baseline_meta.json` |
| Validator agreement and traced disagreements | `scripts/validator_agreement.py`, `scripts/trace_disagreements.py` | `results/validator_agreement.*`, `validator_disagreements.json` |
| Real-commit edit mix, reweighting, classifier replay | `scripts/public_history.py` | `results/history.json`, `summary_history.csv`, `summary_history_compat.csv` |
| Sampler yield and reach | `scripts/run_experiments.py`, `scripts/analyze.py` | `results/summary_public_yield.csv`, `summary_exercise.csv` |
| Keyword accounting on public schemas | `scripts/public_keywords.py` | `results/public_unsupported_keywords.json`, `summary_keyword.csv` |
| Markup checks and their mutation test | `scripts/run_experiments.py`, `scripts/run_sensitivity.py`, `scripts/trace_misses.py` | `results/summary_markup.csv`, `checker_sensitivity.csv`, `trace_misses.json` |
| Figures, tables, macros | `scripts/make_figures.py`, `scripts/make_macros.py` | `results/figures/`, `paper/generated/` |
| Browser replay of rjsf and JSON Editor, render probe | `scripts/build_browser_cases.py`, `scripts/run_browser.py`, `baselines/browser/replay.mjs` | `data/browser/cases.json`, `results/browser/`, `results/raw_browser.csv`, `summary_browser*.csv`, `browser_validators.csv`, `browser_public_render.csv`, `browser_meta.json` |
| Transition browser replay (plan, strict format oracle, outcomes, pairs, statistics) | `scripts/build_transition_plan.py`, `scripts/run_transitions.py`, `baselines/browser/transition.mjs`, `src/schemaui/formatoracle.py` | `data/transitions/plan.json.gz`, `manifest.json`, `results/transitions/`, `results/raw_transitions.csv`, `transition_*.csv`, `transition_stats.json`, `transition_meta.json`; repeat of the load step of both generators by `scripts/check_transition_repeat.py` in `results/transitions/repeat_load_*.jsonl.gz`, `transition_repeat.json` |
| Validation profiles and disagreement causes | `src/schemaui/profiles.py`, `scripts/validator_profiles.py`, `baselines/browser/native.mjs` | `results/validator_profiles.*`, `results/compose/validator_profiles.*`, `results/validator_profiles_v1plan.*` (the earlier plan) |
| Pinned external references and the bundle | `scripts/fetch_external.py`, `src/schemaui/external.py` | `data/public/external/` |
| Second rule set and witness search | `src/schemaui/compat.py`, `scripts/public_history.py` | `results/summary_history_compat_v2.csv`, `history.json` |
| Second corpus (compose-spec) | `scripts/fetch_public.py`, `scripts/build_transition_plan.py --corpus compose`, `scripts/run_transitions.py --corpus compose` | `data/public/history/compose-spec.jsonl.gz`, `data/transitions/compose/`, `results/compose/`, `results/transitions/compose/` |
| Second browser engine (WebKit sample) | `scripts/run_transitions.py --engine webkit --sample 4`, `scripts/compare_engines.py` | `results/webkit/`, `results/transitions/webkit/`, `results/engine_comparison.json` |
| Run-to-run stability of both generators | `scripts/check_transition_repeat.py` | `results/transition_repeat.json`, `results/transitions/repeat_load_*.jsonl.gz` |
| Venue rules and readiness | `scripts/check_venue.py`, `scripts/check_readiness.py` | `results/venue_check.json`, `submission/READINESS_CHECKLIST.md` |
| Citation check | `scripts/verify_citations.py` | `results/citations_verified.json` |
| Validation profile table (Table 1) | `src/schemaui/profiles.py`, `src/schemaui/formats.py`, library source in `baselines/*/node_modules`, confirmed by `validator_profiles.json` | `paper/body.tex` (static table) |
| IEEE Access manuscript, supplement, source zip, checksums | `scripts/package_submission.py` | `submission/manuscript.pdf`, `supplement.pdf`, `source.zip`, `SHA256SUMS` |
