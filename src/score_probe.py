"""Score the sensitivity probe.

Reads  a runs .jsonl file, data/probe.csv, data/eval_sample.csv
Writes results/probe_per_run.csv, results/probe_by_target.csv

Run:  python score_probe.py
      python score_probe.py ../runs/some_runs.jsonl

For every probe run, find the agent's answer on the matching base record
under the same condition, and compare the change between them with the
change the formula predicts:

    agent_shift = answer(nudged) - answer(base)
    deviation   = agent_shift - predicted_shift

Base runs and probe runs must both be in the runs file.

The cross-tab at the end is the point. A record can be:
  accurate and responsive    -> correct
  inaccurate but responsive  -> constant offset; formula shape is right
  inaccurate and unresponsive -> structural error; formula shape is wrong
"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from analyze import recover_number

ROOT = Path(__file__).resolve().parent.parent
PROBE_PATH = ROOT / "data" / "probe.csv"
SAMPLE_PATH = ROOT / "data" / "eval_sample.csv"
DEFAULT_RUNS = ROOT / "runs" / "agent_runs.jsonl"
OUT_DIR = ROOT / "results"

# two answers each rounded to ~0.05 can differ by ~0.1 on their own
TOL_ABS = 0.15
TOL_REL = 0.05
ACCURATE = 0.1   # years, for the base record

KEY = ["condition_id", "doc_id"]


def answer(run):
    v = run.get("parsed_phenoage")
    if v is None or (isinstance(v, float) and np.isnan(v)):
        v = recover_number(run.get("raw_response"))
    return v


def main():
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_RUNS
    if not path.exists():
        sys.exit(f"{path} not found")
    print(f"runs: {path}")

    probe = pd.read_csv(PROBE_PATH)
    sample = pd.read_csv(SAMPLE_PATH)[["record_id", "phenoage"]].rename(
        columns={"record_id": "base_record_id", "phenoage": "base_true"})

    runs = pd.DataFrame([json.loads(l) for l in open(path) if l.strip()])
    for c in KEY:
        if c not in runs:
            runs[c] = "none"
    if "repeat_idx" in runs:
        KEY.append("repeat_idx")
    runs["answer"] = runs.apply(lambda r: answer(r.to_dict()), axis=1)

    p = runs.merge(probe[["record_id", "base_record_id", "target",
                          "nudge", "predicted_shift"]], on="record_id")
    if p.empty:
        sys.exit("no probe runs found in this file")

    base = runs[KEY + ["record_id", "answer"]].rename(
        columns={"record_id": "base_record_id", "answer": "base_answer"})
    df = p.merge(base, on=KEY + ["base_record_id"], how="left")
    df = df.merge(sample, on="base_record_id", how="left")

    missing = df["base_answer"].isna().sum()
    if missing:
        print(f"  warning: {missing} probe runs have no matching base run "
              f"under the same condition -- excluded")
    df = df.dropna(subset=["base_answer", "answer"])

    df["agent_shift"] = df["answer"] - df["base_answer"]
    df["deviation"] = df["agent_shift"] - df["predicted_shift"]
    tol = np.maximum(TOL_ABS, TOL_REL * df["predicted_shift"].abs())
    df["responsive"] = df["deviation"].abs() <= tol
    df["base_accurate"] = (df["base_answer"] - df["base_true"]).abs() <= ACCURATE

    df["kind"] = np.select(
        [df["base_accurate"] & df["responsive"],
         ~df["base_accurate"] & df["responsive"],
         ~df["responsive"]],
        ["correct", "offset_only", "structural"], "other")

    by_target = df.groupby("target").agg(
        n=("responsive", "size"),
        responsive_rate=("responsive", "mean"),
        predicted=("predicted_shift", "first"),
        median_agent_shift=("agent_shift", "median"),
    ).round(3)

    pd.set_option("display.width", 200)
    print(f"\n{len(df)} scored probe pairs\n")
    print(by_target.to_string())
    print(f"\noverall responsive: {df['responsive'].mean():.1%}")

    print("\nwhat kind of behaviour, per probe pair")
    print(df["kind"].value_counts().to_string())
    print("""
  correct      base answer right, and it moved the right amount
  offset_only  base answer wrong, but it moved the right amount:
               the formula's shape is right, a constant is off
  structural   it did not move the right amount: the formula's
               shape is wrong""")

    OUT_DIR.mkdir(exist_ok=True)
    keep = KEY + ["run_id", "record_id", "base_record_id", "target", "nudge",
                  "base_true", "base_answer", "answer", "predicted_shift",
                  "agent_shift", "deviation", "responsive", "base_accurate",
                  "kind"]
    df[[c for c in keep if c in df]].to_csv(OUT_DIR / "probe_per_run.csv",
                                            index=False)
    by_target.to_csv(OUT_DIR / "probe_by_target.csv")
    print(f"\nwrote {OUT_DIR}/probe_per_run.csv and probe_by_target.csv")


if __name__ == "__main__":
    main()
