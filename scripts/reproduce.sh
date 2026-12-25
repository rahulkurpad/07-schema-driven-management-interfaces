#!/usr/bin/env bash
# One-command reproduction: environment, tests, corpus, experiments, baseline, analysis, figures, macros, citation check, PDF, scan.
# Usage: scripts/reproduce.sh [--offline]
#   --offline  skip the fetch of public snapshots (committed copies are used), the citation check, `npm ci` and the
#              Chromium download (baselines/*/node_modules and baselines/browser/.browsers must then already exist)
# Environment: PYTHON (default python3.13), TECTONIC (default tectonic), PDFLATEX/BIBTEX for the IEEE Access package
# (skipped when pdflatex is missing), SKIP_VENV=1 reuses an existing .venv, TRANSITIONS=analyze reuses the committed
# transition replay traces instead of replaying them (the replay takes about three hours on ten cores).
# Needs Node 20 or later for the react-jsonschema-form baseline and the browser replay. The replay runs a local headless
# Chromium installed by Playwright into baselines/browser/.browsers; pages load from file:// and other requests are aborted. No result depends on wall-clock time or on the build date.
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
if [[ $OFFLINE == 0 ]]; then $PYX scripts/fetch_public.py; fi
$PYX scripts/build_corpus.py
$PYX -c "import hashlib,json;m=json.load(open('data/synthetic/manifest.json'));assert hashlib.sha256(open('data/synthetic/corpus.json','rb').read()).hexdigest()==m['sha256'],'corpus differs from manifest'"
if [[ $OFFLINE == 0 ]]; then (cd baselines/rjsf && npm ci --no-audit --no-fund); fi
export PLAYWRIGHT_BROWSERS_PATH="$PWD/baselines/browser/.browsers"
if [[ $OFFLINE == 0 ]]; then
  (cd baselines/browser && npm ci --no-audit --no-fund && npx playwright install chromium-headless-shell)
fi
(cd baselines/browser && npm run build && npm test)
$PYX scripts/build_browser_cases.py
$PYX -c "import hashlib,json;m=json.load(open('data/browser/manifest.json'));assert hashlib.sha256(open('data/browser/cases.json','rb').read()).hexdigest()==m['sha256'],'browser cases differ from manifest'"
$PYX scripts/run_browser.py
$PYX scripts/build_transition_plan.py
$PYX -c "import gzip,hashlib,json;m=json.load(open('data/transitions/manifest.json'));assert hashlib.sha256(gzip.decompress(open('data/transitions/plan.json.gz','rb').read())).hexdigest()==m['sha256'],'transition plan differs from manifest'"
if [[ "${TRANSITIONS:-replay}" == "analyze" ]]; then $PYX scripts/run_transitions.py --analyze-only; else $PYX scripts/run_transitions.py; fi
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
if [[ $OFFLINE == 0 ]]; then $PYX scripts/verify_citations.py; fi
$PYX scripts/make_macros.py
(cd paper && "$TECTONIC" paper.tex && shasum -a 256 paper.pdf > paper.pdf.sha256)
if command -v "${PDFLATEX:-pdflatex}" >/dev/null; then $PYX scripts/package_submission.py; else echo "skipped: IEEE Access package (needs pdflatex and bibtex)"; fi
$PYX scripts/scan_terms.py
echo "Reproduction complete."
