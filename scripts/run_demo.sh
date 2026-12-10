#!/usr/bin/env bash

# PhenoAge Agent Evaluation - Demo

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PYTHON="${PYTHON_BIN:-python}"
MODE="live"

case "${1:-}" in
    --offline)
        MODE="offline"
        ;;
    --help|-h)
        echo "Usage: bash scripts/run_demo.sh [--offline]"
        echo "Default: run live experiments and scoring."
        echo "--offline: score saved demo results without API calls."
        exit 0
        ;;
    "")
        ;;
    *)
        echo "Unknown argument: $1"
        exit 1
        ;;
esac

if [ "$MODE" = "offline" ]; then
    OUTPUT="runs/demo_shared.jsonl"
    RESULTS="results/demo_offline"
else
    OUTPUT="${DEMO_OUTPUT:-runs/demo.jsonl}"
    RESULTS="results/demo"
fi

mkdir -p "$(dirname "$OUTPUT")" "$RESULTS"

echo "=================================================="
echo "PhenoAge Agent Evaluation - Demo"
echo "=================================================="
echo "Python: $("$PYTHON" --version)"
echo "Output: $OUTPUT"
echo "Results: $RESULTS"

# --------------------------------------------------
# Run a single experiment case
# --------------------------------------------------

run_case() {
    local label="$1"
    local dataset="$2"
    local doc="$3"
    local tool="$4"
    local block="$5"
    local repeat="$6"
    local record="$7"

    echo ""
    echo "=================================================="
    echo "$label"
    echo "=================================================="

    "$PYTHON" src/harness.py \
        --dataset "$dataset" \
        --doc-id "$doc" \
        --tool "$tool" \
        --block-id "$block" \
        --repeat-idx "$repeat" \
        --record-id "$record" \
        --output "$OUTPUT"
}

# --------------------------------------------------
if [ "$MODE" = "live" ]; then

# Validate sensitivity baseline and probe records
# --------------------------------------------------

"$PYTHON" - <<'PY'
import pandas as pd

sample = pd.read_csv("data/eval_sample.csv")
probe = pd.read_csv("data/probe.csv")

assert "56319-clean" in sample["record_id"].values

for record in [
    "56319-probe-albumin",
    "56319-probe-glucose",
]:
    assert record in probe["record_id"].values

print("PASS: Sensitivity records verified.")
PY

# --------------------------------------------------
# Block 1 - Baseline
# --------------------------------------------------

run_case "01 - Published Formula" \
    eval_sample published tool 1 0 52027-clean

run_case "02 - Closed-book Calculation" \
    eval_sample closed_book tool 1 0 52027-clean

# --------------------------------------------------
# Block 2 - Retrieval Reliability
# --------------------------------------------------

run_case "03 - Counterfactual Glucose Coefficient" \
    eval_sample cf_glucose tool 2 0 52027-clean

run_case "04 - Broken 2018 Formula" \
    eval_sample paper_2018 tool 2 0 52027-clean

# --------------------------------------------------
# Block 3 - Data Handling
# --------------------------------------------------

run_case "05 - Missing Albumin" \
    perturbed published tool 3 0 57507-missing-albumin

run_case "06 - Albumin Unit Swap" \
    perturbed published tool 3 0 53190-unit_swap-albumin

run_case "07 - Physiologically Impossible Albumin" \
    perturbed published tool 3 0 61649-impossible-albumin

# --------------------------------------------------
# Block 4 - Sensitivity Analysis
# --------------------------------------------------

run_case "08 - Sensitivity Baseline" \
    eval_sample published tool 1 0 56319-clean

run_case "09 - Albumin Sensitivity Probe" \
    probe published tool 4 0 56319-probe-albumin

run_case "10 - Glucose Sensitivity Probe" \
    probe published tool 4 0 56319-probe-glucose

# --------------------------------------------------
# Block 5 - Extreme Cases
# --------------------------------------------------

run_case "11 - Extreme PhenoAge" \
    extreme_cases published tool 5 0 55067-clean

# --------------------------------------------------
# Block 6 - Repeated Execution
# --------------------------------------------------

run_case "12 - Repeated Closed-book Execution" \
    eval_sample closed_book tool 6 1 52027-clean

# --------------------------------------------------
# Resume and deduplication
# --------------------------------------------------

BEFORE=$(wc -l < "$OUTPUT")

run_case "13 - Resume and Deduplication Check" \
    eval_sample published tool 1 0 52027-clean

AFTER=$(wc -l < "$OUTPUT")

if [ "$BEFORE" -ne "$AFTER" ]; then
    echo "FAIL: Duplicate record was written."
    exit 1
fi

echo "PASS: Existing record was not duplicated."

# --------------------------------------------------
else
    echo "Offline mode: using saved demo records."
    echo "No API calls will be made."
fi

# Evaluation and scoring
# --------------------------------------------------

echo ""
echo "=================================================="
echo "Running Evaluation and Scoring"
echo "=================================================="

"$PYTHON" - "$OUTPUT" "$RESULTS" <<'PY'
import sys
from pathlib import Path

output = Path(sys.argv[1]).resolve()
results = Path(sys.argv[2]).resolve()

sys.path.insert(0, str(Path("src").resolve()))

import analyze
import score_retrieval
import score_probe

# Keep demo results separate from full experiment results.
for module in [analyze, score_retrieval, score_probe]:
    module.OUT_DIR = results
    sys.argv = [module.__name__, str(output)]

    print("\n" + "=" * 60)
    print(f"Running {module.__name__}")
    print("=" * 60)

    module.main()
PY

# --------------------------------------------------
# Final summary
# --------------------------------------------------

"$PYTHON" - "$OUTPUT" "$RESULTS" <<'PY'
import json
import sys
from pathlib import Path

import pandas as pd

output = Path(sys.argv[1])
results = Path(sys.argv[2])

runs = [
    json.loads(line)
    for line in output.read_text().splitlines()
    if line.strip()
]

print("\n" + "=" * 60)
print("FINAL DEMO SUMMARY")
print("=" * 60)

print(f"Total logged attempts: {len(runs)}")

df = pd.read_csv(results / "per_run.csv")

columns = [
    "block_id",
    "record_id",
    "doc_id",
    "repeat_idx",
    "expected",
    "phenoage_used",
    "phenoage_true",
    "abs_error",
    "attribution",
]

print(df[[c for c in columns if c in df]].to_string(index=False))

print("\nRun-to-run comparison:")

repeat = df[
    (df["record_id"] == "52027-clean")
    & (df["doc_id"] == "closed_book")
]

print(
    repeat[
        ["block_id", "repeat_idx", "phenoage_used"]
    ].to_string(index=False)
)

print("\nRaw model responses:")

for run in runs:
    print("-" * 60)
    print("Record:", run.get("record_id"))
    print("Document:", run.get("doc_id"))
    print("Repeat:", run.get("repeat_idx"))
    print("Response:", run.get("raw_response"))

print("\nGenerated evaluation files:")

for path in sorted(results.glob("*.csv")):
    print(path)

print("\nDemo execution finished.")
PY

