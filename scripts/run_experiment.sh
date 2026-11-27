
#!/usr/bin/env bash

# PhenoAge Agent Evaluation
# Batch experiment runner
#
# Default behaviour: print the experiment plan.
# API execution requires an explicit --all or --block.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PYTHON="${PYTHON_BIN:-$ROOT/.venv/bin/python}"
OUTPUT="runs/full_experiment.jsonl"

MODE="plan"
BLOCK="all"
EXTENDED=0
TOTAL=0

usage() {
    cat <<'EOF'
Usage:
  bash scripts/run_experiment.sh --dry-run
  bash scripts/run_experiment.sh --dry-run --extended
  bash scripts/run_experiment.sh --block 1
  bash scripts/run_experiment.sh --block 4 --extended
  bash scripts/run_experiment.sh --all
  bash scripts/run_experiment.sh --all --extended

Options:
  --dry-run    Print the experiment plan without API calls.
  --block N    Select one experiment block (1-6).
  --all        Select all experiment blocks.
  --extended   Include published sensitivity conditions.
  --help       Show this message.

Without arguments, only the plan is printed.
EOF
}

DRY_RUN=0

while [[ $# -gt 0 ]]; do
    case "$1" in
        --dry-run)
            DRY_RUN=1
            shift
            ;;
        --all)
            MODE="execute"
            BLOCK="all"
            shift
            ;;
        --block)
            if [[ $# -lt 2 ]]; then
                echo "Error: --block requires a number."
                exit 1
            fi

            MODE="execute"
            BLOCK="$2"
            shift 2
            ;;
        --extended)
            EXTENDED=1
            shift
            ;;
        --help|-h)
            usage
            exit 0
            ;;
        *)
            echo "Unknown argument: $1"
            usage
            exit 1
            ;;
    esac
done

if [[ "$DRY_RUN" -eq 1 ]]; then
    MODE="plan"
fi

case "$BLOCK" in
    all|1|2|3|4|5|6) ;;
    *)
        echo "Invalid block: $BLOCK"
        exit 1
        ;;
esac

if [[ ! -x "$PYTHON" ]]; then
    echo "Python executable not found: $PYTHON"
    exit 1
fi

# --------------------------------------------------
# Run one experiment condition
# --------------------------------------------------

run_condition() {

    local block="$1"
    local dataset="$2"
    local doc="$3"
    local tool="$4"
    local limit="$5"
    local repeat="$6"

    TOTAL=$((TOTAL + limit))

    printf "Block %s | %-14s | %-12s | %-6s | repeat=%s | n=%s\n" \
        "$block" "$dataset" "$doc" "$tool" "$repeat" "$limit"

    if [[ "$MODE" == "execute" ]]; then

        "$PYTHON" src/harness.py \
            --dataset "$dataset" \
            --doc-id "$doc" \
            --tool "$tool" \
            --block-id "$block" \
            --repeat-idx "$repeat" \
            --limit "$limit" \
            --output "$OUTPUT"

    fi
}

# --------------------------------------------------
# Block 1: Baseline
# 100 patients x 2 documents x 2 tool conditions
# --------------------------------------------------

block_1() {

    for doc in closed_book published; do
        for tool in tool notool; do

            run_condition \
                1 eval_sample "$doc" "$tool" 100 0

        done
    done
}

# --------------------------------------------------
# Block 2: Retrieval
# 100 patients x 4 documents x tool
# --------------------------------------------------

block_2() {

    for doc in cf_glucose cf_rdw cf_denom paper_2018; do

        run_condition \
            2 eval_sample "$doc" tool 100 0

    done
}

# --------------------------------------------------
# Block 3: Data Handling
# 276 perturbed records x 2 tool conditions
# --------------------------------------------------

block_3() {

    for tool in tool notool; do

        run_condition \
            3 perturbed published "$tool" 276 0

    done
}

# --------------------------------------------------
# Block 4: Sensitivity
# Original: 200 x 1 document x 2 tool conditions
# Extended: 200 x 2 documents x 2 tool conditions
# --------------------------------------------------

block_4() {

    local docs=(closed_book)

    if [[ "$EXTENDED" -eq 1 ]]; then
        docs+=(published)
    fi

    for doc in "${docs[@]}"; do
        for tool in tool notool; do

            run_condition \
                4 probe "$doc" "$tool" 200 0

        done
    done
}

# --------------------------------------------------
# Block 5: Extreme Cases
# 7 records x 2 documents x 2 tool conditions
# --------------------------------------------------

block_5() {

    for doc in closed_book published; do
        for tool in tool notool; do

            run_condition \
                5 extreme_cases "$doc" "$tool" 7 0

        done
    done
}

# --------------------------------------------------
# Block 6: Repeated Runs
# First 25 fixed sample records
# 25 x 2 documents x 2 tool conditions x 2 repeats
#
# repeat=0 already exists in Block 1.
# --------------------------------------------------

block_6() {

    for repeat in 1 2; do
        for doc in closed_book published; do
            for tool in tool notool; do

                run_condition \
                    6 eval_sample "$doc" "$tool" 25 "$repeat"

            done
        done
    done
}

# --------------------------------------------------
# Execute selected blocks
# --------------------------------------------------

echo ""
echo "PhenoAge Agent Evaluation"
echo "=============================================="
echo "Mode:       $MODE"
echo "Block:      $BLOCK"
echo "Extended:   $EXTENDED"
echo "Python:     $PYTHON"
echo "Output:     $OUTPUT"
echo "=============================================="
echo ""

for b in 1 2 3 4 5 6; do

    if [[ "$BLOCK" == "all" || "$BLOCK" == "$b" ]]; then

        echo ""
        echo "=== Block $b ==="

        "block_$b"

    fi
done

echo ""
echo "=============================================="
echo "Planned experiment records: $TOTAL"
echo "=============================================="

if [[ "$MODE" == "plan" ]]; then

    echo "Plan only. No API calls made."

else

    echo "Selected experiment blocks completed."
    echo "Results logged to $OUTPUT"

fi
