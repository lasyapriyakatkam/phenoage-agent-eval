
"""Score the sensitivity probe using matched baseline runs.

Reads:
    runs/full_experiment.jsonl
    data/probe.csv
    data/eval_sample.csv

Writes:
    results/probe_per_run.csv
    results/probe_by_target.csv

Baseline: Block 1, eval_sample
Probe:    Block 4, probe

Pairs must share the same model, document, tool condition,
and repeat index.
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

from analyze import load_runs
from parse import parse_phenoage


ROOT = Path(__file__).resolve().parent.parent

PROBE_PATH = ROOT / "data" / "probe.csv"
SAMPLE_PATH = ROOT / "data" / "eval_sample.csv"

DEFAULT_RUNS = ROOT / "runs" / "full_experiment.jsonl"

OUT_DIR = ROOT / "results"


# --------------------------------------------------
# Evaluation thresholds
# --------------------------------------------------

TOL_ABS = 0.15
TOL_REL = 0.05
ACCURATE = 0.1

KEY = [
    "model",
    "condition_id",
    "doc_id",
    "repeat_idx",
]


# --------------------------------------------------
# Answer extraction
# --------------------------------------------------

def answer(run):

    value, _ = parse_phenoage(
        run.get("raw_response")
    )

    return value


# --------------------------------------------------
# Pairing and scoring
# --------------------------------------------------

def build_pairs(runs, probe, sample):

    runs = runs.copy()

    runs["answer"] = runs.apply(
        answer,
        axis=1,
    )

    # Only Block 1 provides baseline answers.
    baseline_runs = runs[
        (runs["block_id"] == 1)
        & (runs["dataset"] == "eval_sample")
        & (runs["repeat_idx"] == 0)
    ].copy()

    # Only Block 4 provides probe answers.
    probe_runs = runs[
        (runs["block_id"] == 4)
        & (runs["dataset"] == "probe")
        & (runs["repeat_idx"] == 0)
    ].copy()

    if probe_runs.empty:
        raise ValueError(
            "No completed Block 4 probe runs found."
        )

    p = probe_runs.merge(
        probe[
            [
                "record_id",
                "base_record_id",
                "target",
                "nudge",
                "predicted_shift",
                "phenoage_true",
            ]
        ],
        on="record_id",
        how="left",
        validate="many_to_one",
    )

    if p["base_record_id"].isna().any():
        raise ValueError(
            "Some probe runs have no matching probe metadata."
        )

    base = baseline_runs[
        KEY + ["record_id", "answer", "run_id"]
    ].rename(
        columns={
            "record_id": "base_record_id",
            "answer": "base_answer",
            "run_id": "base_run_id",
        }
    )

    df = p.merge(
        base,
        on=KEY + ["base_record_id"],
        how="left",
        validate="many_to_one",
        indicator="base_match",
    )

    df = df.merge(
        sample,
        on="base_record_id",
        how="left",
        validate="many_to_one",
    )

    if df["base_true"].isna().any():
        raise ValueError(
            "Some probe records have no baseline ground truth."
        )

    # Preserve incomplete pairs instead of dropping them.
    df["pair_status"] = np.select(
        [
            df["base_match"] != "both",
            df["base_answer"].isna(),
            df["answer"].isna(),
        ],
        [
            "missing_baseline_run",
            "missing_baseline_answer",
            "missing_probe_answer",
        ],
        default="scorable",
    )

    df["scorable"] = (
        df["pair_status"] == "scorable"
    )

    df["agent_shift"] = (
        df["answer"] - df["base_answer"]
    )

    df["deviation"] = (
        df["agent_shift"] - df["predicted_shift"]
    )

    df["tolerance"] = np.maximum(
        TOL_ABS,
        TOL_REL * df["predicted_shift"].abs(),
    )

    df["responsive"] = (
        df["deviation"].abs()
        <= df["tolerance"] + 1e-9
    ).where(df["scorable"])

    df["base_error"] = (
        df["base_answer"] - df["base_true"]
    )

    df["probe_error"] = (
        df["answer"] - df["phenoage_true"]
    )

    df["base_accurate"] = (
        df["base_error"].abs()
        <= ACCURATE + 1e-9
    ).where(df["base_answer"].notna())

    df["probe_accurate"] = (
        df["probe_error"].abs()
        <= ACCURATE + 1e-9
    ).where(df["answer"].notna())

    # Preserve the original behavioural categories.
    responsive = df["responsive"].eq(True)
    base_accurate = df["base_accurate"].eq(True)

    df["kind"] = np.select(
        [
            ~df["scorable"],
            base_accurate & responsive,
            ~base_accurate & responsive,
            df["scorable"] & ~responsive,
        ],
        [
            "unscorable",
            "correct",
            "offset_only",
            "structural",
        ],
        default="other",
    )

    return df


# --------------------------------------------------
# Summary statistics
# --------------------------------------------------

def summarise(df):

    def agg(g):

        valid = g[g["scorable"]]

        n = len(g)
        n_scored = len(valid)

        n_responsive = int(
            valid["responsive"].eq(True).sum()
        )

        return pd.Series({

            "n": n,

            "scored_pairs": n_scored,

            "unscorable_pairs": n - n_scored,

            "pair_coverage": (
                n_scored / n
            ) if n else np.nan,

            "responsive_pairs": n_responsive,

            "overall_responsive_rate": (
                n_responsive / n
            ) if n else np.nan,

            "conditional_responsive_rate": (
                n_responsive / n_scored
            ) if n_scored else np.nan,

            "median_predicted_shift":
                g["predicted_shift"].median(),

            "median_agent_shift":
                valid["agent_shift"].median(),

            "mean_abs_deviation":
                valid["deviation"].abs().mean(),

            "correct": int(
                (g["kind"] == "correct").sum()
            ),

            "offset_only": int(
                (g["kind"] == "offset_only").sum()
            ),

            "structural": int(
                (g["kind"] == "structural").sum()
            ),
        })

    return df.groupby(
        KEY + ["target"],
        dropna=False,
    ).apply(
        agg,
        include_groups=False,
    ).round(3)


# --------------------------------------------------
# Main
# --------------------------------------------------

def main():

    path = (
        Path(sys.argv[1])
        if len(sys.argv) > 1
        else DEFAULT_RUNS
    )

    if not path.exists():
        sys.exit(f"{path} not found")

    print(f"runs: {path}")

    probe = pd.read_csv(PROBE_PATH)

    sample = pd.read_csv(SAMPLE_PATH)[
        ["record_id", "phenoage"]
    ].rename(
        columns={
            "record_id": "base_record_id",
            "phenoage": "base_true",
        }
    )

    runs = load_runs(path)

    df = build_pairs(
        runs,
        probe,
        sample,
    )

    by_target = summarise(df)

    pd.set_option("display.width", 240)

    print(f"\n{len(df)} completed probe runs")

    print("\nPair status:")
    print(df["pair_status"].value_counts().to_string())

    print("\nSensitivity by condition and target:")
    print(by_target.to_string())

    print("\nBehaviour categories:")
    print(df["kind"].value_counts().to_string())

    print("""
  correct      accurate baseline and responsive shift
  offset_only  inaccurate baseline but responsive shift
  structural   observed shift outside the expected tolerance
  unscorable   missing baseline run or numerical answer
""")

    OUT_DIR.mkdir(exist_ok=True)

    keep = KEY + [
        "run_id",
        "base_run_id",
        "record_id",
        "base_record_id",
        "target",
        "nudge",
        "base_true",
        "phenoage_true",
        "base_answer",
        "answer",
        "base_error",
        "probe_error",
        "predicted_shift",
        "agent_shift",
        "deviation",
        "tolerance",
        "pair_status",
        "scorable",
        "responsive",
        "base_accurate",
        "probe_accurate",
        "kind",
    ]

    df[keep].to_csv(
        OUT_DIR / "probe_per_run.csv",
        index=False,
    )

    by_target.to_csv(
        OUT_DIR / "probe_by_target.csv"
    )

    print(
        f"\nwrote {OUT_DIR}/probe_per_run.csv "
        "and probe_by_target.csv"
    )


if __name__ == "__main__":
    main()
