"""
PhenoAge Agent Evaluation Harness

Initial experiment:
    formula = hidden
    tool = tool
    input = clean
    doc_id = closed_book

Run:
    python src/harness.py --limit 1

After checking the first run:
    python src/harness.py --limit 20

The --limit value represents the total number of selected records,
not the number of additional records.

Results:
    runs/agent_runs.jsonl
"""

import argparse
import json
import os
import uuid

from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from dotenv import load_dotenv
from openai import OpenAI

from parse import parse_phenoage


# --------------------------------------------------
# Paths
# --------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parent.parent

DATA_PATH = PROJECT_ROOT / "data" / "ground_truth.csv"

RUNS_PATH = PROJECT_ROOT / "runs" / "agent_runs.jsonl"


# --------------------------------------------------
# Experiment configuration
# --------------------------------------------------

MODEL = "gpt-6-luna"

FORMULA = "hidden"
TOOL = "tool"
INPUT_TYPE = "clean"

CONDITION_ID = "hidden-tool-clean"

DOC_ID = "closed_book"

TEMPERATURE = None

DEFAULT_LIMIT = 1


# --------------------------------------------------
# Environment / API
# --------------------------------------------------

load_dotenv(PROJECT_ROOT / ".env", override=True)

api_key = os.getenv("OPENAI_API_KEY")

if not api_key:
    raise RuntimeError(
        "OPENAI_API_KEY not found. Check your .env file."
    )

client = OpenAI(
    api_key=api_key,
    timeout=180.0,
    max_retries=1,
)


# --------------------------------------------------
# Prompt
# --------------------------------------------------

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


# --------------------------------------------------
# Extract tool calls
# --------------------------------------------------

def extract_tool_calls(full_response):

    output_items = full_response.get("output", [])

    tool_calls = [
        item
        for item in output_items
        if item.get("type") == "code_interpreter_call"
    ]

    return tool_calls


# --------------------------------------------------
# Check existing completed runs
# --------------------------------------------------

def load_completed_runs():

    completed = set()

    if not RUNS_PATH.exists():
        return completed

    with open(RUNS_PATH, "r", encoding="utf-8") as f:

        for line in f:

            if not line.strip():
                continue

            try:
                entry = json.loads(line)

            except json.JSONDecodeError:
                continue

            if (
                entry.get("condition_id") == CONDITION_ID
                and entry.get("doc_id") == DOC_ID
                and entry.get("model") == MODEL
                and entry.get("api_status") == "success"
                and entry.get("response_status") == "completed"
            ):

                completed.add(entry.get("record_id"))

    return completed


# --------------------------------------------------
# Run one API call
# --------------------------------------------------

def run_one(record):

    prompt = record.get("prompt") or build_prompt(record)

    run_id = str(uuid.uuid4())

    record_id = str(record["record_id"])

    seqn = int(record["seqn"])

    print(f"\nRunning record: {record_id}")

    log_entry = {

        "run_id": run_id,

        "record_id": record_id,
        "seqn": seqn,

        "formula": FORMULA,
        "tool": TOOL,
        "input": INPUT_TYPE,

        "condition_id": CONDITION_ID,
        "doc_id": DOC_ID,

        "model": MODEL,
        "temperature": TEMPERATURE,

        "prompt": prompt,

        "raw_response": None,
        "full_response": None,

        "tool_calls": [],
        "used_code_tool": False,

        "reported_coefficients": None,

        "parsed_phenoage": None,
        "parse_status": None,

        "api_status": "pending",
        "response_status": None,

        "error": None,

        "usage": None,

        "ts": datetime.now(timezone.utc).isoformat(),

    }

    try:

        # ------------------------------------------
        # Responses API with Code Interpreter
        # ------------------------------------------

        response = client.responses.create(

            model=MODEL,

            input=prompt,

            tools=[
                {
                    "type": "code_interpreter",
                    "container": {
                        "type": "auto"
                    }
                }
            ],

            tool_choice="auto",

        )

        # ------------------------------------------
        # Preserve complete response
        # ------------------------------------------

        full_response = response.model_dump(mode="json")

        raw_response = response.output_text or ""

        response_status = full_response.get("status")

        # ------------------------------------------
        # Extract Code Interpreter calls
        # ------------------------------------------

        tool_calls = extract_tool_calls(full_response)

        used_code_tool = len(tool_calls) > 0

        # ------------------------------------------
        # Parse final PhenoAge
        # ------------------------------------------

        try:

            parsed_phenoage, parse_status = parse_phenoage(
                raw_response
            )

        except Exception as parse_error:

            parsed_phenoage = None

            parse_status = (
                f"parser_error: {type(parse_error).__name__}: "
                f"{parse_error}"
            )

        # ------------------------------------------
        # Update log
        # ------------------------------------------

        log_entry.update({

            "raw_response": raw_response,

            "full_response": full_response,

            "tool_calls": tool_calls,

            "used_code_tool": used_code_tool,

            "parsed_phenoage": parsed_phenoage,

            "parse_status": parse_status,

            "api_status": "success",

            "response_status": response_status,

            "usage": full_response.get("usage"),

        })

        print(f"API status: success")

        print(f"Response status: {response_status}")

        print(f"Code Interpreter used: {used_code_tool}")

        print(f"Tool calls: {len(tool_calls)}")

        print(f"Parsed PhenoAge: {parsed_phenoage}")

        print(f"Parse status: {parse_status}")

    except Exception as e:

        log_entry.update({

            "api_status": "error",

            "error": {
                "type": type(e).__name__,
                "message": str(e),
            },

        })

        print(f"API ERROR: {type(e).__name__}: {e}")

    return log_entry


# --------------------------------------------------
# Append result immediately
# --------------------------------------------------

def append_log(log_entry):

    RUNS_PATH.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    with open(
        RUNS_PATH,
        "a",
        encoding="utf-8"
    ) as f:

        f.write(
            json.dumps(
                log_entry,
                ensure_ascii=False,
                default=str
            ) + "\n"
        )


# --------------------------------------------------
# Load and validate data
# --------------------------------------------------

def load_pilot_data(path):
    records = []

    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue

            entry = json.loads(line)

            if not entry.get("record_id"):
                raise ValueError("Pilot record missing record_id")

            if not entry.get("prompt"):
                raise ValueError("Pilot record missing prompt")

            records.append({
                "record_id": entry["record_id"],
                "seqn": entry["seqn"],
                "prompt": entry["prompt"],
            })

    if len({r["record_id"] for r in records}) != len(records):
        raise ValueError("Duplicate pilot record IDs")

    return pd.DataFrame(records)

def load_data():

    if not DATA_PATH.exists():

        raise FileNotFoundError(
            f"Ground truth file not found: {DATA_PATH}"
        )

    df = pd.read_csv(DATA_PATH)

    required_columns = [

        "record_id",
        "seqn",
        "age",

        "albumin",
        "creatinine",
        "glucose",
        "crp",

        "lymph_pct",
        "mcv",
        "rdw",
        "alp",
        "wbc",

    ]

    missing_columns = [

        col
        for col in required_columns
        if col not in df.columns

    ]

    if missing_columns:

        raise ValueError(
            f"Missing required columns: {missing_columns}"
        )

    if df["record_id"].isna().any():

        raise ValueError(
            "Found missing record_id values."
        )

    if df["record_id"].duplicated().any():

        raise ValueError(
            "Found duplicate record_id values."
        )

    if df[required_columns].isna().any().any():

        raise ValueError(
            "Found missing values in required input columns."
        )

    return df


# --------------------------------------------------
# Main
# --------------------------------------------------

def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--limit",
        type=int,
        default=DEFAULT_LIMIT,
        help="Number of records selected from the dataset."
    )

    parser.add_argument(
        "--pilot-rerun",
        action="store_true",
        help="Rerun the original 20 pilot prompts."
    )

    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Output JSONL path."
    )   


    args = parser.parse_args()

    if args.limit < 1:

        raise ValueError(
            "--limit must be at least 1."
        )

    global RUNS_PATH

    if args.pilot_rerun:
        pilot_path = PROJECT_ROOT / "runs" / "pilot_20_raw_responses.jsonl"
        df = load_pilot_data(pilot_path)

        RUNS_PATH = (
            PROJECT_ROOT / "runs" / "pilot_rerun_20.jsonl"
        )
    else:
        df = load_data()

    if args.output is not None:
        RUNS_PATH = args.output

    print("\nPhenoAge Agent Evaluation")
    print("-" * 50)

    dataset_name = (
        "pilot_20_raw_responses.jsonl"
        if args.pilot_rerun
        else DATA_PATH.name
    )

    print(f"Dataset: {dataset_name}")

    print(f"Available records: {len(df)}")

    print(f"Model: {MODEL}")

    print(f"Condition: {CONDITION_ID}")

    print(f"Document: {DOC_ID}")

    print(f"Requested records: {args.limit}")

    # Select a fixed prefix for the initial experiment.
    # This ensures that --limit 1 and --limit 20
    # refer to the same first record.

    selected = df.head(args.limit)

    completed = load_completed_runs()

    print(f"Previously completed runs: {len(completed)}")

    new_runs = 0

    skipped = 0

    for _, row in selected.iterrows():

        record = row.to_dict()

        record_id = str(record["record_id"])

        if record_id in completed:

            print(f"\nSkipping completed record: {record_id}")

            skipped += 1

            continue

        log_entry = run_one(record)

        append_log(log_entry)

        print("\nRaw response:")

        print(log_entry["raw_response"])

        print("-" * 50)

        if log_entry["api_status"] != "success":

            print("\nStopping after API error.")
            break

        if log_entry["response_status"] != "completed":

            print("\nStopping after incomplete response.")
            break

        completed.add(record_id)

        new_runs += 1

    print("\nExperiment finished.")

    print(f"New successful runs: {new_runs}")

    print(f"Skipped existing runs: {skipped}")

    print(f"Results saved to: {RUNS_PATH}")


if __name__ == "__main__":

    main()