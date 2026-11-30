#!/usr/bin/env bash
# Collect -> judge with rules (engine C, no AI) -> apply scope -> scrub -> build the site.
# Used by GitHub Actions and runnable locally:  bash scripts/run_pipeline.sh
# Page-based sources (こくちーず, PR TIMES, 都美術館, Web search) are only collected here;
# their extraction (engine B) is run by hand:  python -m extract --export N / --import FILE
set -euo pipefail
cd "$(dirname "$0")/.."

PY="${PYTHON:-python}"
[ -x .venv/bin/python ] && [ -z "${PYTHON:-}" ] && PY=.venv/bin/python

echo "== collect";            $PY -m collectors
echo "== judge (rules)";      $PY -m extract --engine rules
echo "== scope recheck";      $PY -m extract --recheck
echo "== scrub feed text";    $PY -m extract --scrub
echo "== build site";         $PY -m sitegen
