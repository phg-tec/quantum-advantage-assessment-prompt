#!/usr/bin/env bash
# Run the LLM assessment study with the frozen prompt.
#   bash llm_study/run.sh zoo      # 96 Quantum Algorithm Zoo entries
#   bash llm_study/run.sh audit    # 81 sessions, 100 audited records
#   bash llm_study/run.sh analyze  # tables in llm_study/analysis/
# Sequential run: PARALLEL=1 bash llm_study/run.sh zoo
# After a failed session (for example at a usage limit) no new session starts;
# running the same command again later assesses only the rows still missing.
set -euo pipefail
cd "$(dirname "$0")/.."
PROMPT_SHA=88cfb727e515937699ef9ed8d74ae522e892363a90da5819695de22624bda6ad
PARALLEL=${PARALLEL:-8}
PY=${PYTHON:-python3}

actual=$($PY -c "import hashlib,pathlib;print(hashlib.sha256(pathlib.Path('supplementary/llm_assessment_prompt.txt').read_text().encode()).hexdigest())")
if [ "$actual" != "$PROMPT_SHA" ]; then
  echo "The prompt is not the frozen version (expected ${PROMPT_SHA:0:12}, found ${actual:0:12})." >&2
  exit 1
fi

case "${1:-}" in
  zoo|audit) $PY scripts/run_llm_assessment.py "llm_study/$1/entries.csv" --parallel "$PARALLEL" --stop-on-error --no-color ;;
  analyze)   $PY scripts/analyze_llm_study.py --prompt-sha "${PROMPT_SHA:0:12}" ;;
  *) echo "usage: bash llm_study/run.sh zoo|audit|analyze" >&2; exit 2 ;;
esac
