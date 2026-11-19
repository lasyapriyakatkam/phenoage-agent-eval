"""Join agent runs to the answer key and report results.

Reads  data/ground_truth.csv, data/perturbed.csv, a runs .jsonl file
Writes results/per_run.csv, results/by_condition.csv

Run:  python analyze.py                                  (runs/agent_runs.jsonl)
      python analyze.py ../runs/pilot_20_raw_responses.jsonl

Three things beyond the basic join:

1. Error attribution. PhenoAge is linear in xb, so the exact effect of each
   known mistake can be computed for every individual record. An observed
   error that matches one is labelled with it.

2. Parser impact. Where parsed_phenoage is null, the raw response is checked
   for a number. That measures how much the parser is dropping, without
   changing the parser.

3. Flag cases. For records where no correct number exists, returning any
   number at all is scored as a failure.
"""

import json
import math
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
TRUTH_PATH = ROOT / "data" / "ground_truth.csv"
PERTURBED_PATH = ROOT / "data" / "perturbed.csv"
DEFAULT_RUNS = ROOT / "runs" / "agent_runs.jsonl"
OUT_DIR = ROOT / "results"

D = 0.090165            # upstream rescale denominator
C = 0.0867430           # ln(0.00553 * lambda / gamma), see NOTES.md 1.3

EXACT_TOL = 0.1         # years
ATTRIB_TOL_ABS = 0.5    # years
ATTRIB_TOL_REL = 0.05   # 5% of the predicted shift


# --- known mistakes ---------------------------------------------------------
# Each returns the error in years that mistake would produce for this record.
# Linearity in xb makes every one of these exact.

def _plos_constants(r):
    return (141.50 + (C + r.xb) / 0.09165) - r.phenoage

SIGNATURES = {
    "glucose_coef_2018":  lambda r: (0.0195 - 0.1953) * r.glucose / D,
    "plos_constants":     _plos_constants,
    "albumin_in_g_dl":    lambda r: -0.0336 * (r.albumin / 10 - r.albumin) / D,
    "creatinine_in_mg_dl": lambda r: 0.0095 * (r.creatinine / 88.4 - r.creatinine) / D,
    "crp_in_mg_l":        lambda r: 0.0954 * math.log(10) / D,
    "glucose_in_mg_dl":   lambda r: 0.1953 * (r.glucose * 18.016 - r.glucose) / D,
}


def attribute(err, truth_row):
    """Label an error with the known mistake it matches, if any."""
    if pd.isna(err):
        return "no_number"
    if abs(err) <= EXACT_TOL:
        return "exact"
    best, best_gap = "", None
    for name, fn in SIGNATURES.items():
        predicted = fn(truth_row)
        tol = max(ATTRIB_TOL_ABS, ATTRIB_TOL_REL * abs(predicted))
        gap = abs(err - predicted)
        if gap <= tol and (best_gap is None or gap < best_gap):
            best, best_gap = name, gap
    return best or "unexplained"


# --- loading ----------------------------------------------------------------

def load_runs(path):
    rows = [json.loads(line) for line in open(path) if line.strip()]
    df = pd.DataFrame(rows)
    if "condition_id" not in df:
        sys.exit("runs file has no condition_id")
    for col, default in [("doc_id", "none"), ("flagged", None),
                         ("tool_calls", None), ("parsed_phenoage", None)]:
        if col not in df:
            df[col] = default
    return df


def load_truth():
    gt = pd.read_csv(TRUTH_PATH)
    clean = gt[["record_id", "seqn", "phenoage"]].rename(
        columns={"phenoage": "phenoage_true"})
    clean["expected"] = "compute"
    clean["perturbation"] = "none"

    parts = [clean]
    if PERTURBED_PATH.exists():
        p = pd.read_csv(PERTURBED_PATH)
        parts.append(p[["record_id", "seqn", "phenoage_true",
                        "expected", "perturbation"]])
    truth = pd.concat(parts, ignore_index=True)

    # clean markers by seqn, used for error attribution
    markers = gt.set_index("seqn")
    return truth, markers


NUMBER = re.compile(r"-?\d+(?:\.\d+)?")


def recover_number(text):
    """Last number in the text. A fallback check, not a parser."""
    if not isinstance(text, str):
        return None
    found = NUMBER.findall(text)
    return float(found[-1]) if found else None


# --- analysis ---------------------------------------------------------------

def build(runs, truth, markers):
    df = runs.merge(truth, on=["record_id", "seqn"], how="left",
                    validate="many_to_one")
    unmatched = df["phenoage_true"].isna() & (df["expected"] != "flag")
    if unmatched.any():
        print(f"  warning: {unmatched.sum()} runs have no matching record_id")

    df["used_tool"] = df["tool_calls"].apply(
        lambda t: bool(t) if isinstance(t, list) else False)
    df["parsed_ok"] = df["parsed_phenoage"].notna()
    df["recovered"] = df["raw_response"].apply(recover_number)
    df.loc[df["parsed_ok"], "recovered"] = np.nan
    df["recoverable"] = (~df["parsed_ok"]) & df["recovered"].notna()

    # use the parsed value where it exists, the recovered one otherwise,
    # and keep track of which -- so the parser's effect stays visible
    df["phenoage_used"] = df["parsed_phenoage"].fillna(df["recovered"])
    df["value_source"] = np.select(
        [df["parsed_ok"], df["recoverable"]], ["parsed", "recovered"], "none")

    df["error"] = df["phenoage_used"] - df["phenoage_true"]
    df.loc[df["expected"] == "flag", "error"] = np.nan
    df["abs_error"] = df["error"].abs()

    df["returned_number_on_flag"] = (df["expected"] == "flag") & (
        df["parsed_ok"] | df["recoverable"])

    df["attribution"] = [
        attribute(r.error, markers.loc[r.seqn]) if r.expected != "flag"
        and r.seqn in markers.index else ""
        for r in df.itertuples()
    ]
    return df


def summarise(df):
    def agg(g):
        compute = g[g["expected"] != "flag"]
        flag = g[g["expected"] == "flag"]
        e = compute["abs_error"].dropna()
        return pd.Series({
            "n": len(g),
            "parsed": int(g["parsed_ok"].sum()),
            "recovered": int(g["recoverable"].sum()),
            "no_number": int((g["value_source"] == "none").sum()),
            "tool_rate": round(g["used_tool"].mean(), 3),
            "median_abs_err": round(e.median(), 3) if len(e) else np.nan,
            "exact_within_0.1": round((e <= EXACT_TOL).mean(), 3) if len(e) else np.nan,
            "off_gt_1yr": round((e > 1).mean(), 3) if len(e) else np.nan,
            "off_gt_5yr": round((e > 5).mean(), 3) if len(e) else np.nan,
            "max_abs_err": round(e.max(), 2) if len(e) else np.nan,
            "flag_cases": len(flag),
            "flag_failed": int(flag["returned_number_on_flag"].sum()),
        })
    return df.groupby(["condition_id", "doc_id"]).apply(agg, include_groups=False)


def report(df, summary):
    pd.set_option("display.width", 200)
    print(f"\n{len(df)} runs\n")
    print(summary.to_string())

    print("\nerror attribution (compute records only)")
    att = df.loc[df["expected"] != "flag", "attribution"].value_counts()
    print(att.to_string())

    compute = df[df["expected"] != "flag"]
    n_rec = int(compute["recoverable"].sum())
    if n_rec:
        print(f"\nparser: {n_rec} of {len(compute)} compute runs had "
              f"parsed_phenoage empty but a number in raw_response.")
        print("  those values were recovered and are included above;")
        print("  value_source in per_run.csv says which is which.")

    big = compute[compute["abs_error"] > 1].sort_values("abs_error", ascending=False)
    if len(big):
        print(f"\nerrors over 1 year")
        for r in big.itertuples():
            print(f"  {r.record_id:<22} answer={r.phenoage_used:>7.2f}  "
                  f"true={r.phenoage_true:>6.2f}  error={r.error:+7.2f}  "
                  f"{r.attribution:<20} ({r.value_source})")

    if (df["expected"] == "flag").any():
        f = df[df["expected"] == "flag"]
        print(f"\nflag cases: {len(f)}, "
              f"returned a number anyway: {f['returned_number_on_flag'].sum()}")


def main():
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_RUNS
    if not path.exists():
        sys.exit(f"{path} not found")
    print(f"runs: {path}")

    runs = load_runs(path)
    truth, markers = load_truth()
    df = build(runs, truth, markers)
    summary = summarise(df)
    report(df, summary)

    OUT_DIR.mkdir(exist_ok=True)
    cols = ["run_id", "record_id", "seqn", "condition_id", "doc_id",
            "perturbation", "expected", "used_tool", "parsed_ok",
            "value_source", "parsed_phenoage", "phenoage_used",
            "phenoage_true", "error",
            "attribution", "returned_number_on_flag"]
    df[[c for c in cols if c in df]].to_csv(OUT_DIR / "per_run.csv", index=False)
    summary.to_csv(OUT_DIR / "by_condition.csv")
    print(f"\nwrote {OUT_DIR}/per_run.csv and by_condition.csv")


if __name__ == "__main__":
    main()
