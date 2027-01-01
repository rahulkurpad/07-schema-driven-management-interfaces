# Study 07: schema-driven management interfaces under schema evolution

Measurement method and outcome taxonomy for forms generated from JSON Schema and OpenAPI models under schema evolution. A headless prototype generator, two idealised hand-maintenance baselines and react-jsonschema-form are measured, and react-jsonschema-form and JSON Editor are also driven through a local headless browser, on a controlled schema-evolution corpus and on pinned commit histories of 18 public SchemaStore files and of the Compose Specification schema, including a browser replay across all of their real transitions (Chromium, with a fixed sample repeated in WebKit). Every validator verdict names its validation profile (`src/schemaui/profiles.py`). Paper text: `paper/body.tex` with `abstract.tex`, `keywords.tex` and `back.tex`, wrapped by `paper/paper_access.tex` (IEEE Access template, the submission) and `paper/paper.tex` (IEEEtran preprint layout, `paper/paper.pdf`).

## What is here

| Path | Content |
| --- | --- |
| `src/schemaui/` | Generator (`uimodel.py`), HTML renderer, static markup checks, instance sampler and mutator, evolution operators, compatibility classifier, experiment harness, statistics |
| `data/synthetic/` | Evolution corpus (`corpus.json`, 120 chains, 300 single-edit pairs) and `manifest.json` with its SHA-256 |
| `data/public/` | Pinned SchemaStore and compose-spec commit histories (`history/*.jsonl.gz`, `history_plan.json`, `compose_plan.json`), the SchemaStore documents they reference (`external/`), Swagger Petstore, `provenance.json`, upstream licence texts |
| `results/` | Raw outputs (`raw_*.csv`), summaries (`summary_*.csv`, `tests.csv`, `stats.json`), figures, citation check, markup-check mutation test |
| `scripts/` | Pipeline steps and `reproduce.sh` |
| `baselines/rjsf/` | Headless react-jsonschema-form and Ajv worker (Node, `package-lock.json`) |
| `baselines/browser/` | Browser replay of react-jsonschema-form and JSON Editor in a local headless Chromium (Playwright, `package-lock.json`, Node tests) |
| `data/browser/` | Browser replay records and entry plans with their SHA-256 |
| `data/transitions/` | Frozen transition replay plans (`plan.json.gz`; `compose/` for compose-spec) and their manifests with the SHA-256 |
| `results/transitions/` | Transition replay traces and render probes per generator and mode (`compose/` and `webkit/` for the second corpus and engine) |
| `results/validator_profiles.*`, `results/compose/` | Validation-profile verdicts and disagreement causes per record and version; compose-spec replay results |
| `submission/` | IEEE Access submission package: manuscript, supplement, source, venue plan, cover letter, declarations, checklist, checksums |
| `tests/` | pytest tests |
| `docs/` | Analysis plan and development log |

## Reproduce

```
scripts/reproduce.sh            # needs python3.13, Node 20+, network for pip, npm, the Chromium download and the citation check, tectonic for the PDF, pdflatex and bibtex for the IEEE Access package
scripts/reproduce.sh --offline  # skips fetching public snapshots and the citation check
SKIP_VENV=1 scripts/reproduce.sh --offline   # reuse an existing .venv
```

The full run takes several hours on ten cores, almost all of it the transition replays; `TRANSITIONS=analyze scripts/reproduce.sh --offline` reuses its committed traces and takes several minutes. Results, figures and the PDF are deterministic given the seeds and
`SOURCE_DATE_EPOCH` (the two `results/raw_*.csv.gz` files carry their write time in the gzip header; their decompressed contents are identical across runs); elapsed time is written to `results/timing.local.json`, which is not tracked and is not a result.

## Licences

Code Apache-2.0 (`LICENSE`). Data and results CC BY 4.0 (`LICENSE-DATA`). Text and figures CC BY 4.0 (`LICENSE-TEXT`).
Public schema snapshots are unmodified copies and keep their upstream Apache-2.0 licence (`data/public/licenses/`); sources and notices are in `NOTICE.md`.

## AI assistance

See `AI_DISCLOSURE.md`.

## Scope of the markup checks

The checks are static structure and constraint exposure checks. The browser replay enters data through input events and is not an accessibility test. No accessibility tool was run and no accessibility claim is made.

## Submission

`submission/README.md` names the target venues and lists what is in the package. `submission/READINESS_CHECKLIST.md`, written by `scripts/check_readiness.py`, gives the readiness verdict and its blockers.

See `DATA_CARD.md` and `LIMITATIONS.md`.
