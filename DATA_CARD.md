# Data card

## Summary

Synthetic schema-evolution corpus, pinned commit histories of public schemas, and per-instance outcomes of generated forms.
No personal data. Licences: data CC BY 4.0 (`LICENSE-DATA`); public snapshots Apache-2.0 upstream.

## Files

| File | Rows | Description |
| --- | --- | --- |
| `data/synthetic/corpus.json` | 120 chains (1080 versions), 300 pairs | Base models, edit operator, family and full schema document of each version |
| `data/synthetic/manifest.json` | - | Counts, operator list, SHA-256 of `corpus.json` |
| `data/public/history/*.jsonl.gz` | 18 files, 498 commits | One JSON line per commit that touched a SchemaStore file from 2021-01-01 to 2025-12-01, plus the last commit before: commit id, date, SHA-256 and exact file text |
| `data/public/history_plan.json` | - | The commit list of each file and the SchemaStore commit it was read from |
| `data/public/history/compose-spec.jsonl.gz`, `data/public/compose_plan.json` | 1 file, 84 commits | Compose Specification schema (`schema/compose-spec.json`), every commit from 2021-01-01 to 2025-12-01 plus the last before, two upstream commits that are not valid JSON left out and listed |
| `data/public/external/` | 109 referring commits, 193 documents | SchemaStore documents referenced by the pinned files, each at the commit of the referring file: exact texts, per-commit URL to SHA-256 index, manifest |
| `data/public/petstore-openapi.yaml` | 1 | Swagger Petstore OpenAPI definition at a pinned commit |
| `data/public/provenance.json` | - | SHA-256 of each bundle, first and last commit, Petstore commit and hash |
| `results/raw_instances.csv.gz` | about 1.0 million | One row per form submission: study, unit, step, interface, instance kind, violated keyword, oracle verdict, accepted, equal, oracle verdict of the submitted value, error count |
| `results/raw_markup.csv` | 67k | Static structure and constraint exposure check pass and total counts per version and interface |
| `results/raw_exercise.csv` | 1.7k | Optional positions and keyword types reached by samples and mutants, per version |
| `results/raw_baseline_instances.csv.gz`, `raw_baseline_markup.csv` | about 0.1 million, 63k | react-jsonschema-form baseline on the chain corpus and the public histories, with the Ajv verdict on each raw instance (`ajv_ok`, `ajv_kw`) |
| `results/validator_agreement.csv`, `.json`, `validator_disagreements.json` | - | Oracle against Ajv by study and instance kind, and the traced disagreements |
| `results/summary_history_compat.csv` | 2 | Classifier replay on real commit transitions |
| `results/trace_misses.json`, `history.json`, `summary_public_yield.csv` | - | Miss traces, public change mix, yield per public schema |
| `results/raw_coverage.csv` | 8.6k | Nodes, controls, raw nodes, leaf coverage, keyword counts, raw reasons per version and level |
| `results/raw_generation.csv` | 1.7k | Sampler attempts, kept, failure reasons |
| `results/raw_compat.csv` | 1.3k | Predicted and sampled compatibility, control edits per step |
| `results/summary_*.csv`, `tests.csv`, `stats.json` | - | Estimates, intervals, paired tests |
| `results/checker_sensitivity.csv` | 7 | Mutation test of the markup checks |
| `results/citations_verified.json` | - | Crossref and URL check of every reference |
| `data/browser/cases.json`, `manifest.json` | 20 schemas, 155 records | Browser replay set: 14 feature probes and the first version of the six base models (8 valid, 8 invalid each), with the reference verdict, the violated keywords and the generator-neutral entry plan of every record; SHA-256 in the manifest |
| `results/browser/traces_<generator>.jsonl.gz` | 155 per generator | Every action of every replay: step status, value read back, submit result, event counts, page and console errors, the generator's own validator verdict on the raw record |
| `results/browser/render_<generator>.jsonl`, `results/browser_public_render.csv` | 24 per generator | Render probe of the last SchemaStore snapshots and Petstore schemas: rendered, controls, unsupported notices, errors |
| `results/raw_browser.csv` | 310 | One row per replay: outcome, lost/changed/added values, step counts, events, validator verdict, cause |
| `results/summary_browser*.csv`, `browser_validators.csv`, `browser_meta.json` | - | Outcomes by generator, kind and feature, causes, validator disagreements, versions and trace SHA-256 |
| `data/transitions/plan.json.gz`, `manifest.json` | 480 transitions, 498 versions, 3,289 records (1,115 also typed) | Frozen transition replay plan: per transition the commits and change class; per record the sampled value, its class (both, stale, new-only), reference, strict2020 and standard verdicts under both versions and the entry plans for both forms; SHA-256 of the decompressed plan in the manifest |
| `data/transitions/compose/` | 83 transitions, 84 versions, 617 records | The same plan for the compose-spec history |
| `results/compose/`, `results/webkit/`, `results/transitions/{compose,webkit}/` | one row per replay | Compose-spec replay and WebKit sample replay, same files as the main replay |
| `results/validator_profiles.*`, `results/compose/validator_profiles.*`, `results/engine_comparison.json`, `results/summary_history_compat_v2.csv` | one row per pair | Validation-profile verdicts and causes, engine comparison, both rule sets against both ground truths |
| `results/transitions/render_<generator>.jsonl.gz` | 498 per generator | Every schema version mounted in an empty form: rendered, controls, page errors |
| `results/transitions/traces_{load,typed}_<generator>.jsonl.gz` | one row per replay | Every replay of a supported transition: submit result and stored value, events, page and console errors, the generator's own validator verdict; typed traces also carry every action |
| `results/raw_transitions.csv`, `transition_*.csv`, `transition_stats.json`, `transition_meta.json` | one row per replay | Outcomes under the reference validator of the form's version, silent loss, cause, paired migration effects, validator agreement, support per transition, clustered estimates, versions and trace SHA-256 |

Instances are not stored. They are regenerated from the seed `"{study}:{unit}:v{step}"` and the sampler code.

## Generation

Base models are original works. Operators and chains are seeded (`scripts/build_corpus.py`). Public snapshots are downloaded by
`scripts/fetch_public.py` from the commit list in `data/public/history_plan.json` (written once by `fetch_public.py plan --clone` from a blobless clone of SchemaStore) and checked against SHA-256 on every load.

## Known issues

* Sampled instances are not real records. The sampler yields instances for all 18 public schemas; only two versions of `dependabot-2.0` yield none. It leaves most deep optional positions unvisited (see `results/summary_exercise.csv` and `results/summary_public_yield.csv`).
* Several public files use draft-04 or draft-07 vocabulary and references to other SchemaStore files. They are used as published; the referenced files are pinned at the referring commit. Versions that Ajv cannot compile are excluded from the rjsf comparison and counted in `results/baseline_meta.json`.
* The reference profile asserts six formats; the standard profile, Ajv and JSON Editor check more (see `results/validator_profiles.json`).
* The commit lists were read from SchemaStore at the commit recorded in `data/public/provenance.json`. `fetch_public.py` needs those commits to remain available upstream; the committed bundles do not.
