#!/usr/bin/env bash
# One-command reproduction: environment, tests, corpus, experiments, baseline, analysis, figures, macros, citation check, PDF, scan.
# Usage: scripts/reproduce.sh [--offline]
#   --offline  skip the fetch of public snapshots (committed copies are used), the citation check, `npm ci` and the
#              Chromium download (baselines/*/node_modules and baselines/browser/.browsers must then already exist)
# Environment: PYTHON (default python3.13), TECTONIC (default tectonic), PDFLATEX/BIBTEX for the IEEE Access package
# (skipped when pdflatex is missing), SKIP_VENV=1 reuses an existing .venv, TRANSITIONS=analyze reuses the committed
# transition replay traces instead of replaying them (the replays take about four hours on ten cores: the SchemaStore
# histories in Chromium, the compose-spec history in Chromium and a quarter of the SchemaStore transitions in WebKit).
# Needs Node 20 or later for the react-jsonschema-form baseline and the browser replay. The replay runs a local headless
# Chromium and WebKit installed by Playwright into baselines/browser/.browsers; pages load from file:// and other requests are
# aborted. External references resolve only from the pinned copies in data/public/external/ (scripts/fetch_external.py,
# run online only). No result depends on wall-clock time or on the build date.
set -euo pipefail
cd "$(dirname "$0")/.."
PY=${PYTHON:-python3.13}
TECTONIC=${TECTONIC:-tectonic}
OFFLINE=0
[[ "${1:-}" == "--offline" ]] && OFFLINE=1
export SOURCE_DATE_EPOCH=1797984000
export PYTHONHASHSEED=0
export TECTONIC

if [[ "${SKIP_VENV:-0}" != "1" ]]; then
  "$PY" -m venv .venv
  .venv/bin/python -m pip install --quiet -r requirements.lock
fi
PYX=.venv/bin/python
$PYX -m pytest
if [[ $OFFLINE == 0 ]]; then $PYX scripts/fetch_public.py; $PYX scripts/fetch_external.py; fi
$PYX scripts/build_corpus.py
$PYX -c "import hashlib,json;m=json.load(open('data/synthetic/manifest.json'));assert hashlib.sha256(open('data/synthetic/corpus.json','rb').read()).hexdigest()==m['sha256'],'corpus differs from manifest'"
if [[ $OFFLINE == 0 ]]; then (cd baselines/rjsf && npm ci --no-audit --no-fund); fi
export PLAYWRIGHT_BROWSERS_PATH="$PWD/baselines/browser/.browsers"
if [[ $OFFLINE == 0 ]]; then
  (cd baselines/browser && npm ci --no-audit --no-fund && npx playwright install chromium-headless-shell webkit)
fi
(cd baselines/browser && npm run build && npm test)
$PYX scripts/build_browser_cases.py
$PYX -c "import hashlib,json;m=json.load(open('data/browser/manifest.json'));assert hashlib.sha256(open('data/browser/cases.json','rb').read()).hexdigest()==m['sha256'],'browser cases differ from manifest'"
$PYX scripts/run_browser.py
$PYX scripts/build_transition_plan.py
$PYX scripts/build_transition_plan.py --corpus compose
for d in data/transitions data/transitions/compose; do
  $PYX -c "import gzip,hashlib,json,sys;d=sys.argv[1];m=json.load(open(d+'/manifest.json'));assert hashlib.sha256(gzip.decompress(open(d+'/plan.json.gz','rb').read())).hexdigest()==m['sha256'],d+': transition plan differs from manifest'" "$d"
done
TR_ARGS=()
if [[ "${TRANSITIONS:-replay}" == "analyze" ]]; then TR_ARGS=(--analyze-only); fi
$PYX scripts/run_transitions.py ${TR_ARGS[@]+"${TR_ARGS[@]}"}
$PYX scripts/run_transitions.py --corpus compose ${TR_ARGS[@]+"${TR_ARGS[@]}"}
$PYX scripts/run_transitions.py --engine webkit --sample 4 ${TR_ARGS[@]+"${TR_ARGS[@]}"}
$PYX scripts/compare_engines.py webkit
$PYX scripts/check_transition_repeat.py --analyze-only
$PYX scripts/validator_profiles.py
$PYX scripts/validator_profiles.py --corpus compose
$PYX scripts/run_experiments.py
$PYX scripts/run_baseline.py
$PYX scripts/validator_agreement.py
$PYX scripts/analyze.py
$PYX scripts/public_history.py
$PYX scripts/run_sensitivity.py
$PYX scripts/trace_misses.py
$PYX scripts/trace_disagreements.py
$PYX scripts/public_keywords.py
$PYX scripts/make_figures.py
if [[ $OFFLINE == 0 ]]; then $PYX scripts/verify_citations.py; $PYX scripts/check_venue.py; fi
$PYX scripts/make_macros.py
(cd paper && "$TECTONIC" paper.tex && shasum -a 256 paper.pdf > paper.pdf.sha256)
if command -v "${PDFLATEX:-pdflatex}" >/dev/null; then $PYX scripts/package_submission.py; else echo "skipped: IEEE Access package (needs pdflatex and bibtex)"; fi
$PYX scripts/scan_terms.py
echo "Reproduction complete. Readiness: scripts/check_readiness.py (online) writes submission/READINESS_CHECKLIST.md."
