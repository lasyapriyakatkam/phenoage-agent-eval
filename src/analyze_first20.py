import json

from pathlib import Path

import pandas as pd

from parse import parse_phenoage


ROOT = Path(__file__).resolve().parent.parent

LOG_PATH = ROOT / "runs" / "agent_runs.jsonl"

GT_PATH = ROOT / "data" / "ground_truth.csv"


# Load ground truth

ground_truth = pd.read_csv(GT_PATH)

gt_lookup = ground_truth.set_index("record_id")["phenoage"]


# Load experiment logs

entries = []

with open(LOG_PATH, "r", encoding="utf-8") as f:

    for line in f:

        if not line.strip():
            continue

        entry = json.loads(line)

        if (
            entry.get("condition_id") == "hidden-tool-clean"
            and entry.get("doc_id") == "closed_book"
            and entry.get("model") == "gpt-6-luna"
            and entry.get("api_status") == "success"
        ):

            entries.append(entry)


# Analyze results

results = []

for entry in entries:

    record_id = entry["record_id"]

    parsed, status = parse_phenoage(
        entry.get("raw_response")
    )

    truth = float(gt_lookup.loc[record_id])

    error = (
        abs(parsed - truth)
        if parsed is not None
        else None
    )

    results.append({

        "record_id": record_id,

        "seqn": entry["seqn"],

        "ground_truth": truth,

        "model_phenoage": parsed,

        "absolute_error": error,

        "parse_status": status,

        "used_code_tool": entry["used_code_tool"],

        "tool_calls": len(entry["tool_calls"]),

        "input_tokens": (
            (entry.get("usage") or {}).get("input_tokens", 0)
        ),

        "output_tokens": (
            (entry.get("usage") or {}).get("output_tokens", 0)
        ),

    })


df = pd.DataFrame(results)

df = df.sort_values(
    "record_id"
)


# Save results

OUT_PATH = ROOT / "runs" / "first20_analysis.csv"

df.to_csv(
    OUT_PATH,
    index=False
)


# Summary

print("\n=== FIRST 20 ANALYSIS ===")

print("Total runs:", len(df))

print(
    "Parsed:",
    df["model_phenoage"].notna().sum()
)

print(
    "Tool usage:",
    df["used_code_tool"].sum()
)

print(
    "Mean absolute error:",
    df["absolute_error"].mean()
)

print(
    "Median absolute error:",
    df["absolute_error"].median()
)

print(
    "Maximum absolute error:",
    df["absolute_error"].max()
)

print(
    "\n=== TOP 5 LARGEST ERRORS ==="
)

print(
    df.sort_values(
        "absolute_error",
        ascending=False
    ).head(5).to_string(index=False)
)

print(
    f"\nSaved: {OUT_PATH}"
)