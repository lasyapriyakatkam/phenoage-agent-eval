"""Check marker distributions against physiological ranges.

A unit error is an order-of-magnitude error, so this catches it directly.
Run: python diagnose.py
"""

import pandas as pd
from pathlib import Path

CSV = Path(__file__).resolve().parent.parent / "data" / "ground_truth.csv"

# (unit the formula wants, plausible adult mean, what a wrong unit looks like)
EXPECT = {
    "albumin":    ("g/L",      38, 48,  "if ~4.3, you have g/dL"),
    "creatinine": ("umol/L",   60, 100, "if ~0.9, you have mg/dL"),
    "glucose":    ("mmol/L",    4, 8,   "if ~100, you have mg/dL"),
    "crp":        ("mg/dL",  0.05, 1.5, "if ~4, you have mg/L"),
    "lymph_pct":  ("%",        25, 35,  ""),
    "mcv":        ("fL",       85, 93,  ""),
    "rdw":        ("%",        12, 15,  ""),
    "alp":        ("IU/L",     55, 85,  ""),
    "wbc":        ("10^3/uL",   6, 9,   "if ~7000, you have cells/uL"),
}

df = pd.read_csv(CSV)
print(f"{len(df):,} rows\n")
print(f"{'marker':<12} {'unit':<9} {'mean':>8} {'median':>8} "
      f"{'min':>8} {'max':>8}   check")
print("-" * 78)

for col, (unit, lo, hi, hint) in EXPECT.items():
    m = df[col].mean()
    ok = lo <= m <= hi
    flag = "ok" if ok else f"OUT OF RANGE ({lo}-{hi}) {hint}"
    print(f"{col:<12} {unit:<9} {m:8.2f} {df[col].median():8.2f} "
          f"{df[col].min():8.2f} {df[col].max():8.2f}   {flag}")

print()
import numpy as np
slope, intercept = np.polyfit(df["age"], df["phenoage"], 1)
print(f"age mean        {df['age'].mean():.1f}")
print(f"phenoage mean   {df['phenoage'].mean():.1f}")
print(f"slope ~age      {slope:.3f}   (expect near 1)")
print(f"accel mean      {df['phenoage_accel'].mean():+.2e}  (must be ~0, OLS)")
print(f"accel median    {df['phenoage_accel'].median():+.3f}")
print(f"accel skew      {df['phenoage_accel'].skew():.2f}   "
      f"(positive skew explains a negative median)")