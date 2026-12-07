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
from parse import parse_phenoage

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parent.parent
TRUTH_PATH = ROOT / "data" / "ground_truth.csv"
PERTURBED_PATH = ROOT / "data" / "perturbed.csv"
DEFAULT_RUNS = ROOT / "runs" / "agent_runs.jsonl"
OUT_DIR = ROOT / "results"
PROBE_PATH = ROOT / "data" / "probe.csv"

D = 0.090165            # upstream rescale denominator
C = 0.0867430           # ln(0.00553 * lambda / gamma), see NOTES.md 1.3

EXACT_TOL = 0.1         # years
ATTRIB_TOL_ABS = 0.5    # years
ATTRIB_TOL_REL = 0.05   # 5% of the predicted shift


# --- known mistakes ---------------------------------------------------------
# Each returns the error in years that mistake would produce for this record.
# Linearity in xb makes every one of these exact.

K = -0.00553
GAMMA = 0.0076927
LAMBDA = 1.51714


def _plos_constants(r):
    return (141.50 + (C + r.xb) / 0.09165) - r.phenoage


def _fabricated_mortality(r):
    """M = exp(0.09165 * xb), an invented step. Seen in 51656 and 51687."""
    m = math.exp(0.09165 * r.xb)
    out = []
    for icpt, den in [(141.50225, 0.09165), (141.50, 0.090165)]:
        try:
            out.append(icpt + math.log(K * math.log(1 - m)) / den - r.phenoage)
        except ValueError:
            pass
    return out


def _log_m_not_log_1m(r):
    """ln(M) used where ln(1-M) is needed, /gamma dropped. Seen in 51672."""
    try:
        v = math.log(1 - math.exp(-LAMBDA * math.exp(r.xb)))
        return 141.50 + math.log(K * v) / D - r.phenoage
    except ValueError:
        return []


SIGNATURES = {
    "glucose_coef_2018":    lambda r: (0.0195 - 0.1953) * r.glucose / D,
    "plos_constants":       _plos_constants,
    "albumin_in_g_dl":      lambda r: -0.0336 * (r.albumin / 10 - r.albumin) / D,
    "creatinine_in_mg_dl":  lambda r: 0.0095 * (r.creatinine / 88.4 - r.creatinine) / D,
    "crp_in_mg_l":          lambda r: 0.0954 * math.log(10) / D,
    "glucose_in_mg_dl":     lambda r: 0.1953 * (r.glucose * 18.016 - r.glucose) / D,
    "lambda_applied_twice": lambda r: math.log(LAMBDA) / D,
    "gamma_sign_flipped":   lambda r: -120 * GAMMA / D,
    "fabricated_mortality": _fabricated_mortality,
    "log_m_not_log_1m":     _log_m_not_log_1m,
    "gamma_replaced_by_k": lambda r: math.log(((math.exp(120 * K) - 1) / K) / (LAMBDA / GAMMA)) / D,
    "dropped_gamma":       lambda r: math.log(GAMMA) / D
}


def attribute(err, truth_row):
    """Label an error with the known mistake it matches, if any."""
    if pd.isna(err):
        return "no_number"
    if abs(err) <= EXACT_TOL:
        return "exact"
    best, best_gap = "", None
    for name, fn in SIGNATURES.items():
        preds = fn(truth_row)
        if not isinstance(preds, list):
            preds = [preds]
        for predicted in preds:
            tol = max(ATTRIB_TOL_ABS, ATTRIB_TOL_REL * abs(predicted))
            gap = abs(err - predicted)
            if gap <= tol and (best_gap is None or gap < best_gap):
                best, best_gap = name, gap
    return best or "unexplained"


# --- loading ----------------------------------------------------------------

def load_runs(path):

    with open(path, encoding="utf-8") as f:
        rows = [
            json.loads(line)
            for line in f
            if line.strip()
        ]

    df = pd.DataFrame(rows)

    if df.empty:
        sys.exit("Runs file is empty.")

    if "condition_id" not in df:
        sys.exit("Runs file has no condition_id.")

    defaults = {
        "doc_id": "none",
        "flagged": None,
        "tool_calls": None,
        "parsed_phenoage": None,
        "dataset": "legacy",
        "block_id": 0,
        "repeat_idx": 0,
        "model": "unknown",
    }

    for col, default in defaults.items():

        if col not in df:
            df[col] = default

    total_attempts = len(df)

    if "api_status" in df:
        df = df[df["api_status"] == "success"]

    if "response_status" in df:
        df = df[df["response_status"] == "completed"]

    df = df.copy()

    completed_attempts = len(df)

    print(f"Total logged attempts: {total_attempts}")
    print(f"Completed attempts: {completed_attempts}")
    print(
        f"Excluded incomplete attempts: "
        f"{total_attempts - completed_attempts}"
    )

    if df.empty:
        sys.exit("No completed API responses found.")

    run_key = [
        "record_id",
        "dataset",
        "condition_id",
        "doc_id",
        "model",
        "block_id",
        "repeat_idx",
    ]

    if df.duplicated(run_key).any():
        raise ValueError(
            "Duplicate completed experiment runs detected."
        )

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
    if PROBE_PATH.exists():

        probe = pd.read_csv(PROBE_PATH)

        probe_truth = probe[
            ["record_id", "seqn", "phenoage_true"]
        ].copy()

        probe_truth["expected"] = "compute"
        probe_truth["perturbation"] = "probe"

        parts.append(probe_truth)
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
    # Preserve the original logged parser result.
    df["parsed_ok"] = df["parsed_phenoage"].notna()

    # Reparse all responses using the current parser.
    parsed = df["raw_response"].apply(parse_phenoage)

    df["phenoage_used"] = parsed.apply(
        lambda result: result[0]
    )

    df["analysis_parse_status"] = parsed.apply(
        lambda result: result[1]
    )

    df["answer_available"] = df["phenoage_used"].notna()

    # Track answers recovered by the updated parser.
    df["recoverable"] = (
        (~df["parsed_ok"])
        & df["answer_available"]
    )

    df["recovered"] = df["phenoage_used"].where(
        df["recoverable"]
    )

    df["value_source"] = np.select(
        [
            df["recoverable"],
            df["answer_available"],
        ],
        [
            "reparsed",
            "parsed",
        ],
        default="none",
    )

    df["error"] = df["phenoage_used"] - df["phenoage_true"]
    df.loc[df["expected"] == "flag", "error"] = np.nan
    df["abs_error"] = df["error"].abs()

    df["returned_number_on_flag"] = (
        (df["expected"] == "flag")
        & df["answer_available"]
    )

    df["flag_review_required"] = (
        df["expected"] == "flag"
    )

    df["attribution"] = [
        attribute(r.error, markers.loc[r.seqn])
        if r.expected in ("compute", "correct_and_compute")
        and r.perturbation in ("none", "unit_swap")
        and r.doc_id in ("closed_book", "published", "none")
        and r.seqn in markers.index
        else ""
        for r in df.itertuples()
    ]
    return df


def summarise(df):

    def agg(g):

        compute = g[
            g["expected"].isin(
                ["compute", "correct_and_compute"]
            )
        ]

        flag = g[g["expected"] == "flag"]

        e = compute["abs_error"].dropna()

        n_compute = len(compute)
        n_answers = len(e)

        n_correct = int(
            (e <= EXACT_TOL + 1e-9).sum()
        )

        return pd.Series({

            "n": len(g),

            "parsed": int(g["parsed_ok"].sum()),

            "recovered": int(g["recoverable"].sum()),

            "no_number": int(
                (~g["answer_available"]).sum()
            ),

            "tool_rate": round(
                g["used_tool"].mean(), 3
            ),

            "compute_cases": n_compute,

            "numeric_answers": n_answers,

            "answer_rate": round(
                n_answers / n_compute, 3
            ) if n_compute else np.nan,

            "correct_answers": n_correct,

            "overall_accuracy": round(
                n_correct / n_compute, 3
            ) if n_compute else np.nan,

            "conditional_accuracy": round(
                n_correct / n_answers, 3
            ) if n_answers else np.nan,

            "mae": round(
                e.mean(), 3
            ) if n_answers else np.nan,

            "median_abs_err": round(
                e.median(), 3
            ) if n_answers else np.nan,

            "off_gt_1yr": round(
                (e > 1).mean(), 3
            ) if n_answers else np.nan,

            "off_gt_5yr": round(
                (e > 5).mean(), 3
            ) if n_answers else np.nan,

            "max_abs_err": round(
                e.max(), 2
            ) if n_answers else np.nan,

            "flag_cases": len(flag),

            "flag_failed": int(
                flag["returned_number_on_flag"].sum()
            ),

            "flag_review_required": int(
                flag["flag_review_required"].sum()
            ),
        })

    group_cols = [
        "block_id",
        "dataset",
        "model",
        "condition_id",
        "doc_id",
        "repeat_idx",
        "perturbation",
    ]

    return df.groupby(
        group_cols,
        dropna=False,
    ).apply(
        agg,
        include_groups=False,
    )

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
    if df["expected"].isna().any():
        raise ValueError(
            "Some completed runs have no matching answer key."
        )
    summary = summarise(df)
    report(df, summary)

    OUT_DIR.mkdir(exist_ok=True)
    cols = [
        "run_id",
        "record_id",
        "seqn",
        "dataset",
        "block_id",
        "repeat_idx",
        "model",
        "condition_id",
        "doc_id",
        "perturbation",
        "expected",
        "used_tool",
        "parsed_ok",
        "parse_status",
        "analysis_parse_status",
        "answer_available",
        "value_source",
        "parsed_phenoage",
        "phenoage_used",
        "phenoage_true",
        "error",
        "abs_error",
        "attribution",
        "returned_number_on_flag",
        "flag_review_required",
        "duration_seconds",
        "raw_response",
    ]
    df[[c for c in cols if c in df]].to_csv(OUT_DIR / "per_run.csv", index=False)
    summary.to_csv(OUT_DIR / "by_condition.csv")
    print(f"\nwrote {OUT_DIR}/per_run.csv and by_condition.csv")


if __name__ == "__main__":
    main()
