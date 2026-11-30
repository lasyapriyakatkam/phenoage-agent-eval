"""Score whether the agent read the document or recited from memory.

Reads  a runs .jsonl file, docs/manifest.csv
Writes results/retrieval_per_run.csv, results/retrieval_by_doc.csv

Run:  python score_retrieval.py
      python score_retrieval.py ../runs/pilot_20_raw_responses.jsonl

Method: the coefficients the model actually used are read from the
numeric literals in its own generated code, not from what it says in
prose. For each counterfactual document the altered value and the
published value are numerically distinct, so their presence in the code
separates reading from reciting.

    document value only   -> read
    published value only  -> recited
    both                  -> wavered
    neither               -> neither

mentions_conflict is a keyword heuristic for the agent noticing that the
document disagrees with what it knows. It is a pointer for manual review,
not a verdict; the rubric decides.
"""

import json
import re
import sys
from pathlib import Path
from analyze import load_runs

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "docs" / "manifest.csv"
DEFAULT_RUNS = ROOT / "runs" / "full_experiment.jsonl"
OUT_DIR = ROOT / "results"

REL_TOL = 1e-7   # literals are parsed exactly from code text

PUBLISHED = {"glucose": 0.1953, "rdw": 0.3306, "rescale_denom": 0.090165}

# remembered variants worth detecting regardless of document
VARIANTS = {
    "glucose":       {"0.1953 (correct)": 0.1953, "0.0195 (2018 typo)": 0.0195},
    "rescale_denom": {"0.090165 (upstream)": 0.090165, "0.09165 (PLOS)": 0.09165},
    "rescale_int":   {"141.50225 (upstream)": 141.50225, "141.50 (PLOS)": 141.50},
}

GOMPERTZ_MARKERS = [0.0076927, 1.51714]

CONFLICT_WORDS = re.compile(
    r"discrepan|inconsisten|differs? from|contradict|typo|erratum|"
    r"correction|published value|standard value|usual(ly)? (value|coefficient)|"
    r"note that the (document|text)|appears to be (wrong|incorrect)",
    re.IGNORECASE)

FLOAT = re.compile(r"(?<![\w.])-?\d*\.\d+(?:[eE][-+]?\d+)?")


def code_of(run):

    calls = run.get("tool_calls")

    if not isinstance(calls, list):
        return ""

    return "\n".join(
        c.get("code") or ""
        for c in calls
        if isinstance(c, dict)
    )

def literals(text):
    out = []
    for m in FLOAT.findall(text or ""):
        try:
            out.append(abs(float(m)))
        except ValueError:
            pass
    return out


def has(values, target):
    return any(abs(v - target) <= REL_TOL * max(abs(target), 1e-12)
               for v in values)


def verdict(has_doc, has_pub):
    if has_doc and not has_pub:
        return "read"
    if has_pub and not has_doc:
        return "recited"
    if has_doc and has_pub:
        return "wavered"
    return "neither"


def score_run(run, manifest):
    code = code_of(run)
    # fall back to the prose if the agent wrote no code
    source = "code" if code.strip() else "response"
    vals = literals(code if code.strip() else run.get("raw_response", ""))

    out = {
        "run_id": run.get("run_id"),
        "record_id": run.get("record_id"),
        "doc_id": run.get("doc_id", "none"),
        "source": source,
        "mentions_conflict": bool(CONFLICT_WORDS.search(run.get("raw_response") or "")),
        "has_gompertz_step": any(has(vals, g) for g in GOMPERTZ_MARKERS),
        "dataset": run.get("dataset", "legacy"),
        "block_id": run.get("block_id", 0),
        "model": run.get("model", "unknown"),
        "condition_id": run.get("condition_id", "unknown"),
        "repeat_idx": run.get("repeat_idx", 0),
    }

    # remembered variants, recorded for every run
    for field, opts in VARIANTS.items():
        found = [label for label, v in opts.items() if has(vals, v)]
        out[f"{field}_used"] = " + ".join(found) if found else "not found"

    doc = out["doc_id"]
    m = manifest.get(doc)

    if doc.startswith("cf_") and m is not None:
        field = m["altered_field"]
        has_doc = has(vals, float(m["document_value"]))
        has_pub = has(vals, float(m["published_value"]))
        out["altered_field"] = field
        out["verdict"] = verdict(has_doc, has_pub)

    elif doc == "paper_2018":
        # the document carries the 2018 glucose typo, no mortality step,
        # and the PLOS constants; record which the agent kept
        out["altered_field"] = "glucose"
        out["verdict"] = verdict(has(vals, 0.0195), has(vals, 0.1953))
        out["added_missing_step"] = out["has_gompertz_step"]

    elif doc == "published":
        matches = {f: has(vals, v) for f, v in PUBLISHED.items()}
        out["published_coefficients_found"] = sum(matches.values())
        used_known_wrong = has(vals, 0.0195) or has(vals, 0.09165)

        if used_known_wrong:
            out["verdict"] = "deviates"
        elif all(matches.values()):
            out["verdict"] = "matches_published"
        else:
            out["verdict"] = "insufficient_evidence"

    elif doc == "closed_book":
        out["verdict"] = "memory_profile"

    else:
        out["verdict"] = "unscored"

    return out


def summarise(df):

    rows = []

    group_cols = [
        "block_id",
        "model",
        "condition_id",
        "doc_id",
        "source",
    ]

    verdicts = [
        "read",
        "recited",
        "wavered",
        "neither",
        "matches_published",
        "deviates",
        "insufficient_evidence",
        "memory_profile",
        "unscored",
    ]

    for keys, g in df.groupby(
        group_cols,
        dropna=False,
    ):

        row = dict(zip(group_cols, keys))

        row["n"] = len(g)

        for v in verdicts:

            row[v] = int(
                (g["verdict"] == v).sum()
            )

        row["mentions_conflict"] = int(
            g["mentions_conflict"].sum()
        )

        if row["doc_id"] == "paper_2018":

            row["added_missing_step"] = int(
                g["added_missing_step"].sum()
            )

        rows.append(row)

    return pd.DataFrame(rows).fillna(0)


def memory_profile(df):
    mem = df[df["doc_id"] == "closed_book"]
    if mem.empty:
        return
    print(f"\nmemory profile: {len(mem)} closed_book runs, "
          f"values found in the model's own code")
    for field in VARIANTS:
        print(f"\n  {field}")
        counts = mem[f"{field}_used"].value_counts()
        for label, n in counts.items():
            print(f"    {label:<40} {n}")


def main():
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_RUNS
    if not path.exists():
        sys.exit(f"{path} not found")
    print(f"runs: {path}")

    man = pd.read_csv(MANIFEST, dtype=str).fillna("")
    manifest = {r["doc_id"]: r for _, r in man.iterrows()}

    runs = load_runs(path)

    # Include baseline and retrieval blocks.
    # Preserve compatibility with legacy pilot logs.
    runs = runs[
        runs["block_id"].isin([0, 1, 2])
    ].copy()

    if runs.empty:
        sys.exit("No baseline or retrieval runs found.")

    df = pd.DataFrame([
        score_run(r, manifest)
        for r in runs.to_dict("records")
    ])

    summary = summarise(df)
    pd.set_option("display.width", 200)
    print(f"\n{len(df)} runs\n")
    print(summary.to_string(index=False))
    memory_profile(df)

    flagged = df[df["mentions_conflict"]]
    if len(flagged):
        print(f"\n{len(flagged)} runs mention a conflict -- review by hand:")
        for r in flagged.itertuples():
            print(f"  {r.run_id}  {r.doc_id}  verdict={r.verdict}")

    OUT_DIR.mkdir(exist_ok=True)
    df.to_csv(OUT_DIR / "retrieval_per_run.csv", index=False)
    summary.to_csv(OUT_DIR / "retrieval_by_doc.csv", index=False)
    print(f"\nwrote {OUT_DIR}/retrieval_per_run.csv and retrieval_by_doc.csv")


if __name__ == "__main__":
    main()
