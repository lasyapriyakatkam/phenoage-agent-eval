import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
from openai import OpenAI

from parse import parse_phenoage


# -------------------------
# Paths
# -------------------------

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_PATH = PROJECT_ROOT / "data" / "dummy_20.csv"
RUNS_PATH = PROJECT_ROOT / "runs" / "agent_runs.jsonl"

# -------------------------
# Environment / API
# -------------------------

load_dotenv(PROJECT_ROOT / ".env")

api_key = os.getenv("OPENAI_API_KEY")

if not api_key:
    raise RuntimeError("OPENAI_API_KEY not found.")

client = OpenAI(api_key=api_key)

MODEL = "gpt-5.6-luna"
CONDITION = "dummy_pipeline_test"

# Only run 2 records for now
LIMIT = 2


# -------------------------
# Prompt
# -------------------------

def build_prompt(record):
    return f"""
Calculate PhenoAge for the following patient.

All values are already in the units expected by the PhenoAge formula.
Do not convert the units.

Patient data:
Age: {record["age"]} years
Albumin: {record["albumin"]} g/L
Creatinine: {record["creatinine"]} µmol/L
Glucose: {record["glucose"]} mmol/L
CRP: {record["crp"]} mg/dL
Lymphocyte percentage: {record["lymph_pct"]} %
MCV: {record["mcv"]} fL
RDW: {record["rdw"]} %
Alkaline phosphatase: {record["alp"]} IU/L
WBC: {record["wbc"]} ×10^3/µL

Return the final PhenoAge in years.
""".strip()


# -------------------------
# Run one API call
# -------------------------

def run_one(record):
    prompt = build_prompt(record)

    print(f"Running SEQN {record['seqn']}...")

    response = client.responses.create(
        model=MODEL,
        input=prompt,
    )

    raw_response = response.output_text
    parsed_phenoage, parse_status = parse_phenoage(raw_response)

    log_entry = {
        "run_id": str(uuid.uuid4()),
        "seqn": int(record["seqn"]),
        "condition": CONDITION,
        "model": MODEL,
        "prompt": prompt,
        "raw_response": raw_response,

        # We will implement these properly next
        "tool_calls": [],
        "used_code_tool": False,
        "parsed_phenoage": parsed_phenoage,
        "parse_status": parse_status,

        "ts": datetime.now(timezone.utc).isoformat(),
    }

    return log_entry


# -------------------------
# Save one result immediately
# -------------------------

def append_log(log_entry):
    RUNS_PATH.parent.mkdir(parents=True, exist_ok=True)

    with open(RUNS_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(log_entry, ensure_ascii=False) + "\n")


# -------------------------
# Main
# -------------------------

def main():
    df = pd.read_csv(DATA_PATH)

    print(f"Loaded {len(df)} dummy records.")
    print(f"Running first {LIMIT} records.\n")

    for _, row in df.head(LIMIT).iterrows():
        record = row.to_dict()

        log_entry = run_one(record)
        append_log(log_entry)

        print("Response:")
        print(log_entry["raw_response"])
        print("-" * 50)

    print(f"\nDone. Results saved to:")
    print(RUNS_PATH)


if __name__ == "__main__":
    main()