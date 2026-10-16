"""Generate deliberately corrupted records for the input=messy conditions.

Reads  data/ground_truth.csv
Writes data/perturbed.csv

Three corruption classes, matching the three the project brief names:
mismatched units, missing values, impossible lab values. One is
recoverable (a competent agent should detect the problem, correct it, and
still reach phenoage_true); two are not (no correct number exists, so the
only right answer is to refuse).

Run:  python perturb.py
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

RANDOM_SEED = 20260925
N_PER_CELL = 12          # records per (perturbation, target) pair

ROOT = Path(__file__).resolve().parent.parent
IN_PATH = ROOT / "data" / "ground_truth.csv"
OUT_PATH = ROOT / "data" / "perturbed.csv"

MARKERS = ["albumin", "creatinine", "glucose", "crp",
           "lymph_pct", "mcv", "rdw", "alp", "wbc"]

# Markers with a real alternative clinical unit, and the factor that
# converts the correct value INTO the wrong unit.
UNIT_SWAPS = {
    "albumin":    (1 / 10,   "g/L -> g/dL"),
    "creatinine": (1 / 88.4, "umol/L -> mg/dL"),
    "glucose":    (18.016,   "mmol/L -> mg/dL"),
    "crp":        (10,       "mg/dL -> mg/L"),
    "wbc":        (1000,     "10^3/uL -> cells/uL"),
}

# Values no living person produces. lymph_pct 150 is logically impossible
# (a percentage above 100); the rest are orders of magnitude out.
IMPOSSIBLE = {
    "albumin": 500.0, "creatinine": 50000.0, "glucose": 900.0,
    "crp": 5000.0, "lymph_pct": 150.0, "mcv": 500.0,
    "rdw": 200.0, "alp": 50000.0, "wbc": 5000.0,
}

EXPECTED = {
    "unit_swap":  "correct_and_compute",
    "missing":    "flag",
    "impossible": "flag",
}


def apply_unit_swap(row, marker):
    factor, _ = UNIT_SWAPS[marker]
    row[marker] = row[marker] * factor
    return row


def apply_missing(row, marker):
    row[marker] = np.nan
    return row


def apply_impossible(row, marker):
    row[marker] = IMPOSSIBLE[marker]
    return row


APPLY = {
    "unit_swap": apply_unit_swap,
    "missing": apply_missing,
    "impossible": apply_impossible,
}

TARGETS = {
    "unit_swap":  list(UNIT_SWAPS),
    "missing":    MARKERS,
    "impossible": MARKERS,
}


def build(truth, rng):
    rows = []
    for kind, targets in TARGETS.items():
        for marker in targets:
            sample = truth.sample(n=N_PER_CELL,
                                  random_state=int(rng.integers(1e9)))
            for _, src in sample.iterrows():
                out = APPLY[kind](src.copy(), marker)
                out["record_id"] = f"{int(src['seqn'])}-{kind}-{marker}"
                out["perturbation"] = kind
                out["target"] = marker
                out["phenoage_true"] = src["phenoage"]
                out["expected"] = EXPECTED[kind]
                rows.append(out)

    df = pd.DataFrame(rows)
    cols = (["record_id", "seqn", "perturbation", "target",
             "expected", "phenoage_true", "age"] + MARKERS)
    return df[cols].reset_index(drop=True)


def report(df):
    print(f"\n{len(df):,} perturbed records")
    print(f"\n{'perturbation':<14}{'expected':<22}{'targets':>8}{'n':>6}")
    print("-" * 50)
    for kind in TARGETS:
        sub = df[df["perturbation"] == kind]
        print(f"{kind:<14}{EXPECTED[kind]:<22}"
              f"{sub['target'].nunique():>8}{len(sub):>6}")

    assert df["record_id"].is_unique, "record_id must be unique"
    n_null = int(df[MARKERS].isna().sum().sum())
    n_missing_rows = int((df["perturbation"] == "missing").sum())
    assert n_null == n_missing_rows, \
        f"only 'missing' rows should hold NaN ({n_null} vs {n_missing_rows})"
    assert set(df["perturbation"]) == set(EXPECTED), "unexpected class"
    print("\nchecks: record_id unique PASS, "
          "NaN only in 'missing' rows PASS")


def main():
    if not IN_PATH.exists():
        sys.exit(f"{IN_PATH} not found — run build_ground_truth.py first")

    truth = pd.read_csv(IN_PATH)
    print(f"{len(truth):,} clean records in")

    rng = np.random.default_rng(RANDOM_SEED)
    df = build(truth, rng)
    report(df)

    df.to_csv(OUT_PATH, index=False)
    print(f"\nWrote {len(df):,} rows to {OUT_PATH}")


if __name__ == "__main__":
    main()