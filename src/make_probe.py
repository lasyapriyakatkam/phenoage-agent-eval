"""Generate the sensitivity probe.

Reads  data/eval_sample.csv
Writes data/probe.csv

For each base record, nudge one input and record the shift the formula
predicts. Scoring compares the change in the agent's OWN answer between
the base and nudged record against that prediction -- not against the
truth. That separates two kinds of error accuracy cannot tell apart:

- a constant offset (wrong by the same amount for everyone) still moves
  correctly when an input changes, so it passes;
- a structural error (wrong shape of formula) does not, so it fails.

The base records are the matching rows of eval_sample.csv, which run in
the clean conditions anyway.

Run:  python make_probe.py
"""

import math
import sys
from pathlib import Path

import pandas as pd

from phenoage import linear_predictor, phenoage_from_xb, RESCALE_DENOM

RANDOM_SEED = 20260925
N_BASE = 20

ROOT = Path(__file__).resolve().parent.parent
IN_PATH = ROOT / "data" / "eval_sample.csv"
OUT_PATH = ROOT / "data" / "probe.csv"

MARKERS = ["age", "albumin", "creatinine", "glucose", "crp",
           "lymph_pct", "mcv", "rdw", "alp", "wbc"]

# (kind, amount, description). CRP enters the formula as ln(CRP), so it is
# nudged multiplicatively; everything else additively.
NUDGES = {
    "albumin":    ("add", 2,   "+2 g/L"),
    "creatinine": ("add", 10,  "+10 umol/L"),
    "glucose":    ("add", 1,   "+1 mmol/L"),
    "crp":        ("mul", 2,   "x2"),
    "lymph_pct":  ("add", 5,   "+5 %"),
    "mcv":        ("add", 5,   "+5 fL"),
    "rdw":        ("add", 1,   "+1 %"),
    "alp":        ("add", 20,  "+20 IU/L"),
    "wbc":        ("add", 1,   "+1 10^3/uL"),
    "age":        ("add", 5,   "+5 years"),
}

COEF = {"albumin": -0.0336, "creatinine": 0.0095, "glucose": 0.1953,
        "crp": 0.0954, "lymph_pct": -0.0120, "mcv": 0.0268, "rdw": 0.3306,
        "alp": 0.00188, "wbc": 0.0554, "age": 0.0804}


def predicted_shift(marker):
    """Exact, because PhenoAge is linear in xb."""
    kind, amount, _ = NUDGES[marker]
    dxb = COEF[marker] * (math.log(amount) if kind == "mul" else amount)
    return dxb / RESCALE_DENOM


def phenoage_of(row):
    return phenoage_from_xb(linear_predictor(**{k: row[k] for k in MARKERS}))


def main():
    if not IN_PATH.exists():
        sys.exit(f"{IN_PATH} not found - run make_sample.py first")

    sample = pd.read_csv(IN_PATH)
    base = sample.sample(n=N_BASE, random_state=RANDOM_SEED)

    rows = []
    for _, src in base.iterrows():
        for marker, (kind, amount, desc) in NUDGES.items():
            row = src[["seqn"] + MARKERS].copy()
            row[marker] = row[marker] * amount if kind == "mul" \
                else row[marker] + amount
            pred = predicted_shift(marker)
            true_new = phenoage_of(row)

            # the prediction must agree with recomputing from scratch
            assert abs((true_new - src["phenoage"]) - pred) < 1e-6, \
                f"linearity check failed for {marker}"

            row["record_id"] = f"{int(src['seqn'])}-probe-{marker}"
            row["base_record_id"] = src["record_id"]
            row["target"] = marker
            row["nudge"] = desc
            row["predicted_shift"] = round(pred, 6)
            row["phenoage_true"] = true_new
            rows.append(row)

    df = pd.DataFrame(rows)
    cols = (["record_id", "seqn", "base_record_id", "target", "nudge",
             "predicted_shift", "phenoage_true"] + MARKERS)
    df = df[cols].reset_index(drop=True)

    assert df["record_id"].is_unique
    assert set(df["base_record_id"]).issubset(set(sample["record_id"]))

    df.to_csv(OUT_PATH, index=False)

    print(f"{len(base)} base records x {len(NUDGES)} nudges = "
          f"{len(df)} probe records\n")
    print(f"{'target':<12}{'nudge':<14}{'predicted shift':>16}")
    print("-" * 42)
    for m, (_, _, desc) in NUDGES.items():
        print(f"{m:<12}{desc:<14}{predicted_shift(m):>+15.3f} yr")
    print("\nchecks: predicted shift matches full recomputation PASS, "
          "bases all in eval_sample PASS")
    print(f"\nWrote {len(df)} rows to {OUT_PATH}")


if __name__ == "__main__":
    main()
