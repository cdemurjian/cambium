#!/usr/bin/env bash
# Thin sequential batch wrapper over harness/pipeline/cli.py.
# Runs each study end-to-end; resumable (skips a study whose *_skeleton.json exists).
# Pass-through flags after `--` go to cli.py (e.g. --yolo, --use-staged-files, --claude-code).
#
# Usage:
#   bash scripts/run_batch.sh "jordan-2017 resende-2017" -- --claude-code
#   bash scripts/run_batch.sh "jordan-2017" -- --use-staged-files --yolo
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1

STUDIES="${1:?usage: run_batch.sh \"<study ...>\" -- <cli.py flags>}"
shift
[ "${1:-}" = "--" ] && shift
CLI_FLAGS=("$@")
OUT="${OUTPUT_DIR:-outputs}"

read -r -a LIST <<< "$STUDIES"
for s in "${LIST[@]}"; do
  pdf="input_pdfs/${s}.pdf"
  [ -f "$pdf" ] || pdf="input_pdfs/gold_standard/${s}/${s}.pdf"
  if [ ! -f "$pdf" ]; then echo "!! $s: no PDF found"; continue; fi
  if compgen -G "$OUT/${s}_"*"/"*"_skeleton.json" > /dev/null 2>&1; then
    echo "== $s: skeleton already exists, skipping (resumable) =="; continue
  fi
  printf '\n========== %s ==========\n' "$s"
  uv run python harness/pipeline/cli.py -i "$pdf" --output-dir "$OUT" "${CLI_FLAGS[@]}"
  echo "  [$s] cli.py rc=$?"
done
