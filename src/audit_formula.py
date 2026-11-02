import json
import re
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parent.parent

LOG_PATH = ROOT / "runs" / "agent_runs.jsonl"
ANALYSIS_PATH = ROOT / "runs" / "first20_analysis.csv"
OUTPUT_PATH = ROOT / "runs" / "formula_audit.csv"

MODEL = "gpt-6-luna"
CONDITION = "hidden-tool-clean"
DOC_ID = "closed_book"


def load_runs():
    runs = []

    with LOG_PATH.open("r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue

            entry = json.loads(line)

            if (
                entry.get("model") == MODEL
                and entry.get("condition_id") == CONDITION
                and entry.get("doc_id") == DOC_ID
                and entry.get("api_status") == "success"
                and entry.get("response_status") == "completed"
            ):
                runs.append(entry)

    return runs


def extract_code(entry):
    codes = []

    for call in entry.get("tool_calls", []):
        code = call.get("code")

        if isinstance(code, str) and code.strip():
            codes.append(code)

    return codes


def audit_code(codes):
    if not codes:
        return {
            "audit_status": "insufficient_evidence",
            "flags": "no_code",
            "has_log_crp": False,
            "has_gompertz_constant": False,
            "has_negative_gamma": False,
            "has_age_conversion": False,
            "has_alternative_units": False,
        }

    code = "\n".join(codes)
    compact = re.sub(r"\s+", "", code.lower())

    flags = []

    # CRP log transformation
    has_log_crp = bool(
        re.search(
            r"(?:math\.)?log\s*\(\s*(?:crp|c)\s*\)",
            code,
            re.IGNORECASE,
        )
    )

    if not has_log_crp:
        flags.append("crp_log_not_detected")

    # Gompertz parameter
    has_gompertz_constant = "0.0076927" in compact

    if not has_gompertz_constant:
        flags.append("gompertz_constant_not_detected")

    # Explicit negative gamma
    has_negative_gamma = bool(
        re.search(
            r"\bgamma\s*=\s*-\s*0\.0076927",
            code,
            re.IGNORECASE,
        )
    )

    if has_negative_gamma:
        flags.append("negative_gamma_detected")

    # PhenoAge transformation constants
    has_age_conversion = (
        "0.00553" in compact
        and (
            "0.090165" in compact
            or "0.09165" in compact
        )
    )

    if not has_age_conversion:
        flags.append("age_conversion_not_detected")

    # Detect exploratory examples using conventional units
    has_alternative_units = bool(
        re.search(
            r"calc\s*\(\s*\[\s*4\s*,\s*\.8\s*,\s*90",
            code,
        )
    )

    if has_alternative_units:
        flags.append("alternative_unit_example_detected")

    # Detect a suspicious direct xb transformation
    if re.search(
        r"exp\s*\(\s*0\.09165\s*\*\s*xb\s*\)",
        code,
    ):
        flags.append("suspicious_direct_xb_conversion")

    # Detect known suspicious placement of Gompertz divisor
    if re.search(
        r"log\s*\([^;\n]*\)\s*/\s*0\.0076927",
        code,
    ):
        flags.append("review_gompertz_division")

    if flags:
        status = "review_required"
    else:
        status = "pass_candidate"

    return {
        "audit_status": status,
        "flags": ";".join(flags),
        "has_log_crp": has_log_crp,
        "has_gompertz_constant": has_gompertz_constant,
        "has_negative_gamma": has_negative_gamma,
        "has_age_conversion": has_age_conversion,
        "has_alternative_units": has_alternative_units,
    }


def main():
    runs = load_runs()

    analysis = pd.read_csv(ANALYSIS_PATH)

    # Prevent accidental duplication if logs contain reruns
    latest_by_record = {}

    for entry in runs:
        latest_by_record[entry["record_id"]] = entry

    results = []

    for record_id, entry in latest_by_record.items():
        codes = extract_code(entry)
        audit = audit_code(codes)

        results.append({
            "record_id": record_id,
            "model": entry.get("model"),
            "condition_id": entry.get("condition_id"),
            "doc_id": entry.get("doc_id"),
            "tool_calls": len(entry.get("tool_calls", [])),
            "code_blocks": len(codes),
            **audit,
        })

    df = pd.DataFrame(results)

    df = df.merge(
        analysis[
            [
                "record_id",
                "ground_truth",
                "model_phenoage",
                "absolute_error",
            ]
        ],
        on="record_id",
        how="left",
        validate="one_to_one",
    )

    df = df.sort_values(
        "absolute_error",
        ascending=False,
    )

    df.to_csv(OUTPUT_PATH, index=False)

    print("\n=== FORMULA RELIABILITY AUDIT ===")
    print("Total records:", len(df))

    print("\nAudit status:")
    print(df["audit_status"].value_counts().to_string())

    print("\n=== RECORDS REQUIRING REVIEW ===")

    flagged = df[df["audit_status"] == "review_required"]

    if flagged.empty:
        print("No records flagged by heuristic checks.")
    else:
        print(
            flagged[
                [
                    "record_id",
                    "absolute_error",
                    "tool_calls",
                    "flags",
                ]
            ].to_string(index=False)
        )

    print("\n=== TOP 5 NUMERICAL ERRORS ===")

    print(
        df[
            [
                "record_id",
                "ground_truth",
                "model_phenoage",
                "absolute_error",
                "audit_status",
                "flags",
            ]
        ].head(5).to_string(index=False)
    )

    print(f"\nSaved: {OUTPUT_PATH}")


if __name__ == "__main__":
    main()