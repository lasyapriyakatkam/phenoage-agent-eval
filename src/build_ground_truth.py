"""NHANES 2009-2010 -> data/ground_truth.csv

Downloads four NHANES files, joins on SEQN, computes PhenoAge for every
complete case, and validates the result before writing.

Run:  python src/build_ground_truth.py
"""

import sys
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

from phenoage import (phenoage, linear_predictor, log_one_minus_m,
                      phenoage_from_xb)

# --- configuration ----------------------------------------------------------

CYCLE = "2009-2010"
BASE = "https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2009/DataFiles"

RAW_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"
OUT_PATH = Path(__file__).resolve().parent.parent / "data" / "ground_truth.csv"

FILES = ["DEMO_F", "BIOPRO_F", "CBC_F", "CRP_F", "GLU_F"]

# NHANES variable -> our column name.
# Units already match what the formula expects; NHANES ships the SI
# versions of albumin, creatinine and glucose, so no conversion here.
COLUMNS = {
    "RIDAGEYR": "age",         # years
    "LBDSALSI": "albumin",     # g/L
    "LBDSCRSI": "creatinine",  # umol/L
    "LBDGLUSI": "glucose",     # mmol/L  <- GLU_F, fasting plasma
    "LBXCRP": "crp",           # mg/dL
    "LBXLYPCT": "lymph_pct",   # %
    "LBXMCVSI": "mcv",         # fL
    "LBXRDW": "rdw",           # %
    "LBXSAPSI": "alp",         # IU/L
    "LBXWBCSI": "wbc",         # 10^3/uL
}

MIN_FAST_HOURS = 8   # paper's criterion

AGE_MIN, AGE_MAX = 20, 79   # RIDAGEYR top-codes 80+ as 80, so cut at 79


# --- download ---------------------------------------------------------------

def fetch(name):
    """Download one .XPT if we don't already have it. Returns local path."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    path = RAW_DIR / f"{name}.XPT"
    if path.exists():
        print(f"  {name}: cached")
        return path
    url = f"{BASE}/{name}.XPT"
    print(f"  {name}: downloading {url}")
    try:
        urllib.request.urlretrieve(url, path)
    except Exception as e:
        path.unlink(missing_ok=True)
        sys.exit(
            f"\nDownload failed for {name}: {e}\n"
            f"Open {BASE}/{name}.htm in a browser, right-click the 'Data File'\n"
            f"link, and save it to {RAW_DIR}/{name}.XPT — then re-run."
        )
    return path


def load(name):
    df = pd.read_sas(fetch(name), format="xport")
    print(f"  {name}: {len(df):,} rows, {len(df.columns)} cols")
    return df


# --- build ------------------------------------------------------------------

def build():
    print(f"NHANES {CYCLE}\n")
    frames = [load(n) for n in FILES]

    print("\nJoining on SEQN")
    df = frames[0]
    for f in frames[1:]:
        df = df.merge(f, on="SEQN", how="inner")
    print(f"  merged: {len(df):,} rows")

    # paper required >= 8h fast
    before = len(df)
    fast_hrs = df["PHAFSTHR"] + df["PHAFSTMN"].fillna(0) / 60
    df = df[fast_hrs >= MIN_FAST_HOURS]
    print(f"  fasted >={MIN_FAST_HOURS}h: {len(df):,} rows ({before - len(df):,} dropped)")

    missing = [c for c in COLUMNS if c not in df.columns]
    if missing:
        sys.exit(f"Missing expected columns: {missing}")

    df = df[["SEQN"] + list(COLUMNS)].rename(columns=COLUMNS)
    df = df.rename(columns={"SEQN": "seqn"})
    df["seqn"] = df["seqn"].astype(int)
    df["record_id"] = df["seqn"].astype(str) + "-clean"

    before = len(df)
    df = df[(df["age"] >= AGE_MIN) & (df["age"] <= AGE_MAX)]
    print(f"  age {AGE_MIN}-{AGE_MAX}: {len(df):,} rows ({before - len(df):,} dropped)")

    before = len(df)
    df = df.dropna()
    print(f"  complete cases: {len(df):,} rows ({before - len(df):,} dropped)")

    # log(crp) needs crp > 0
    before = len(df)
    df = df[df["crp"] > 0]
    if before != len(df):
        print(f"  crp > 0: {len(df):,} rows ({before - len(df):,} dropped)")

    return df.reset_index(drop=True)


def compute(df):
    print("\nComputing PhenoAge")
    markers = list(COLUMNS.values())
    df["xb"] = df.apply(lambda r: linear_predictor(**{k: r[k] for k in markers}), axis=1)
    df["log_1m"] = df["xb"].apply(log_one_minus_m)
    df["phenoage"] = df["xb"].apply(phenoage_from_xb)

    slope, intercept = np.polyfit(df["age"], df["phenoage"], 1)
    df["phenoage_accel"] = df["phenoage"] - (slope * df["age"] + intercept)

    extreme = (df["phenoage"] > 120).sum()
    if extreme:
        print(f"  note: {extreme:,} rows with PhenoAge > 120 "
              f"(max {df['phenoage'].max():.0f}) — keeping, these are real")
    return df


# --- validation -------------------------------------------------------------

def validate(df):
    print("\nValidation")

    from phenoage import WORKED_EXAMPLE
    pa = phenoage(**WORKED_EXAMPLE)
    ok = abs(pa - 30.93) < 0.1
    print(f"  worked example: {pa:.2f} (expect ~30.93) {'PASS' if ok else 'FAIL'}")
    assert ok, "formula is wrong — fix phenoage.py first"

    # unit check: order-of-magnitude bands, the real test
    bands = {"albumin": (38, 48), "creatinine": (60, 100), "glucose": (4, 8),
             "crp": (0.05, 1.5), "lymph_pct": (25, 35), "mcv": (85, 93),
             "rdw": (12, 15), "alp": (55, 85), "wbc": (6, 9)}
    bad = [(c, df[c].mean()) for c, (lo, hi) in bands.items()
           if not lo <= df[c].mean() <= hi]
    if bad:
        for c, m in bad:
            print(f"  UNIT CHECK FAIL: {c} mean {m:.2f}, expected {bands[c]}")
        sys.exit(1)
    print("  unit bands:     all 9 markers in range  PASS")

    # calibration: PhenoAge should track chronological age roughly 1:1
    slope, _ = np.polyfit(df["age"], df["phenoage"], 1)
    ok = 0.8 <= slope <= 1.25
    print(f"  slope ~age:     {slope:.3f} (expect ~1)        {'PASS' if ok else 'FAIL'}")

    # OLS residual mean is 0 by construction — this only catches a broken fit
    print(f"  accel mean:     {df['phenoage_accel'].mean():+.1e} (0 by construction)")
    print(f"  accel median:   {df['phenoage_accel'].median():+.3f} "
          f"(skew {df['phenoage_accel'].skew():.2f}, negative is expected)")
    print(f"  correlation:    {df['age'].corr(df['phenoage']):.3f}")


def main():
    df = build()
    df = compute(df)
    validate(df)
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    cols = ["record_id", "seqn"] + [c for c in df.columns
                                    if c not in ("record_id", "seqn")]
    df[cols].to_csv(OUT_PATH, index=False)
    print(f"\nWrote {len(df):,} rows to {OUT_PATH}")


if __name__ == "__main__":
    main()