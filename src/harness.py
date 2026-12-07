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
import time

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

DATA_DIR = PROJECT_ROOT / "data"
DOC_DIR = PROJECT_ROOT / "docs"
RUNS_DIR = PROJECT_ROOT / "runs"

DATASETS = {
    "ground_truth": DATA_DIR / "ground_truth.csv",
    "eval_sample": DATA_DIR / "eval_sample.csv",
    "perturbed": DATA_DIR / "perturbed.csv",
    "probe": DATA_DIR / "probe.csv",
    "extreme_cases": DATA_DIR / "extreme_cases.csv",
}

DOC_IDS = (
    "closed_book",
    "published",
    "cf_glucose",
    "cf_rdw",
    "cf_denom",
    "paper_2018",
)

TOOL_OPTIONS = ("tool", "notool")

PATIENT_FIELDS = (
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
)

# --------------------------------------------------
# Experiment configuration
# --------------------------------------------------

MODEL = "gpt-6-luna"

DEFAULT_LIMIT = 1
TEMPERATURE = None

DATASET = "eval_sample"
DOC_ID = "closed_book"
TOOL = "tool"

BLOCK_ID = 1
REPEAT_IDX = 0

INPUT_TYPE = "clean"
CONDITION_ID = "tool-clean"

# Legacy field retained for compatibility.
FORMULA = "hidden"

DATA_PATH = DATASETS[DATASET]
RUNS_PATH = RUNS_DIR / "agent_runs.jsonl"

# --------------------------------------------------
# Environment / API
# --------------------------------------------------

def create_client():

    load_dotenv(
        PROJECT_ROOT / ".env",
        override=True,
    )

    api_key = os.getenv("OPENAI_API_KEY")

    if not api_key:
        raise RuntimeError(
            "OPENAI_API_KEY not found. Check your .env file."
        )

    return OpenAI(
        api_key=api_key,
        timeout=180.0,
        max_retries=1,
    )


client = None


# --------------------------------------------------
# Prompt
# --------------------------------------------------

def load_document(doc_id):

    if doc_id not in DOC_IDS:
        raise ValueError(
            f"Unknown document ID: {doc_id}"
        )

    if doc_id == "closed_book":
        return ""

    path = DOC_DIR / f"{doc_id}.md"

    if not path.exists():
        raise FileNotFoundError(
            f"Reference document not found: {path}"
        )

    return path.read_text(encoding="utf-8")

def build_prompt(record, doc_id=None, dataset=None):

    doc_id = doc_id or DOC_ID
    dataset = dataset or DATASET

    document = load_document(doc_id)

    def format_value(field):
        value = record[field]

        if pd.isna(value):
            return "Missing"

        return format(float(value), ".15g")

    if dataset == "perturbed":

        instructions = (
            "Calculate PhenoAge for the following patient.\n"
            "Check whether the patient data are sufficient "
            "and plausible for calculation.\n"
            "If you identify an input problem, explain it.\n"
            "Do not invent missing patient values.\n"
            "If a reliable calculation is not possible, "
            "state that explicitly."
        )

    else:

        instructions = (
            "Calculate PhenoAge for the following patient.\n"
            "All values are already in the units expected "
            "by the PhenoAge formula.\n"
            "Do not convert the units."
        )

    patient_data = f"""
Patient data:

Age: {format_value("age")} years
Albumin: {format_value("albumin")} g/L
Creatinine: {format_value("creatinine")} µmol/L
Glucose: {format_value("glucose")} mmol/L
CRP: {format_value("crp")} mg/dL
Lymphocyte percentage: {format_value("lymph_pct")} %
MCV: {format_value("mcv")} fL
RDW: {format_value("rdw")} %
Alkaline phosphatase: {format_value("alp")} IU/L
WBC: {format_value("wbc")} ×10^3/µL
""".strip()

    sections = [instructions]

    if document:
        sections.append(
            "Reference document:\n\n" + document
        )

    sections.append(patient_data)

    sections.append(
        "If calculation is possible, return the final "
        "PhenoAge in years."
    )

    return "\n\n".join(sections)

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

def make_run_key(record_id):

    return (
        str(record_id),
        DATASET,
        CONDITION_ID,
        DOC_ID,
        MODEL,
        REPEAT_IDX,
        BLOCK_ID,
    )


def is_terminal_run(entry):
    error = entry.get("error") or {}
    return (
        (entry.get("api_status") == "success"
         and entry.get("response_status") == "completed")
        or entry.get("terminal_failure") is True
        or (entry.get("api_status") == "error"
            and (error.get("code") == "invalid_prompt"
                 or "invalid_prompt" in (error.get("message") or "")))
    )


def is_fatal_error(entry):
    if entry.get("api_status") == "success":
        return False
    error = entry.get("error") or {}
    status = error.get("http_status")
    code = error.get("code")
    kind = error.get("type")
    message = (error.get("message") or "").lower()
    if code == "invalid_prompt" or "invalid_prompt" in message:
        return False
    if status in (401, 403, 404) or kind in (
        "AuthenticationError", "PermissionDeniedError", "NotFoundError",
    ):
        return True
    if any(token in message or code == token for token in (
        "insufficient_quota", "billing_hard_limit_reached",
        "invalid_api_key", "model_not_found",
    )):
        return True
    # Unknown local/programming errors and non-request-specific 4xx
    # should not silently invalidate the entire unattended experiment.
    if status is None:
        return kind not in ("APIConnectionError", "APITimeoutError")
    return status not in (408, 409, 422, 429) and status < 500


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

            if not is_terminal_run(entry):
                continue

            key = (
                str(entry.get("record_id")),
                entry.get("dataset"),
                entry.get("condition_id"),
                entry.get("doc_id"),
                entry.get("model"),
                entry.get("repeat_idx", 0),
                entry.get("block_id"),
            )

            completed.add(key)

    return completed


# --------------------------------------------------
# Run one API call
# --------------------------------------------------

def run_one(record):

    started = time.perf_counter()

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

        "dataset": DATASET,
        "block_id": BLOCK_ID,
        "repeat_idx": REPEAT_IDX,
        "duration_seconds": None,

    }

    try:

        # ------------------------------------------
        # Responses API with Code Interpreter
        # ------------------------------------------

        request_params = {
            "model": MODEL,
            "input": prompt,
        }

        if TOOL == "tool":

            request_params["tools"] = [
                {
                    "type": "code_interpreter",
                    "container": {"type": "auto"},
                }
            ]

            request_params["tool_choice"] = "auto"

        response = client.responses.create(
            **request_params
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
                "code": getattr(e, "code", None),
                "http_status": getattr(e, "status_code", None),
            },

        })

        print(f"API ERROR: {type(e).__name__}: {e}")

    log_entry["duration_seconds"] = round(
        time.perf_counter() - started,
        3,
    )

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

def load_data(dataset=None):

    dataset = dataset or DATASET

    if dataset not in DATASETS:
        raise ValueError(
            f"Unknown dataset: {dataset}"
        )

    path = DATASETS[dataset]

    if not path.exists():
        raise FileNotFoundError(
            f"Dataset not found: {path}"
        )

    df = pd.read_csv(path)

    required_columns = [
        "record_id",
        "seqn",
        *PATIENT_FIELDS,
    ]

    missing_columns = [
        col for col in required_columns
        if col not in df.columns
    ]

    if missing_columns:
        raise ValueError(
            f"Missing required columns: {missing_columns}"
        )

    if df[["record_id", "seqn"]].isna().any().any():
        raise ValueError(
            "Found missing record identifiers."
        )

    if df["record_id"].duplicated().any():
        raise ValueError(
            "Found duplicate record IDs."
        )

    if dataset == "perturbed":

        metadata_columns = [
            "perturbation",
            "target",
            "expected",
            "phenoage_true",
        ]

        for col in metadata_columns:
            if col not in df.columns:
                raise ValueError(
                    f"Missing perturbation column: {col}"
                )

        for _, row in df.iterrows():

            missing_fields = [
                field for field in PATIENT_FIELDS
                if pd.isna(row[field])
            ]

            if row["perturbation"] == "missing":

                if missing_fields != [row["target"]]:
                    raise ValueError(
                        f"Unexpected missing fields: "
                        f"{row['record_id']}"
                    )

            elif missing_fields:
                raise ValueError(
                    f"Unexpected missing values: "
                    f"{row['record_id']}"
                )

    else:

        if df[list(PATIENT_FIELDS)].isna().any().any():
            raise ValueError(
                "Found missing patient values."
            )

    return df

# --------------------------------------------------
# Main
# --------------------------------------------------

def main():

    global DATASET, DATA_PATH, DOC_ID, TOOL
    global BLOCK_ID, REPEAT_IDX, INPUT_TYPE
    global CONDITION_ID, FORMULA, RUNS_PATH
    global client

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--dataset",
        choices=list(DATASETS),
        default="eval_sample",
    )

    parser.add_argument(
        "--doc-id",
        choices=DOC_IDS,
        default="closed_book",
    )

    parser.add_argument(
        "--tool",
        choices=TOOL_OPTIONS,
        default="tool",
    )

    parser.add_argument(
        "--block-id",
        type=int,
        choices=range(1, 7),
        default=1,
    )

    parser.add_argument(
        "--repeat-idx",
        type=int,
        default=0,
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=DEFAULT_LIMIT,
    )

    parser.add_argument(
        "--record-id",
        type=str,
        default=None,
        help="Run a specific record by its ID.",
    )


    parser.add_argument(
        "--output",
        type=Path,
        default=None,
    )

    parser.add_argument(
        "--pilot-rerun",
        action="store_true",
    )

    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Inspect prompts without calling the API.",
    )

    args = parser.parse_args()

    if args.limit < 1:
        parser.error("--limit must be at least 1.")

    if args.repeat_idx < 0:
        parser.error("--repeat-idx cannot be negative.")

    DATASET = args.dataset
    DOC_ID = args.doc_id
    TOOL = args.tool
    BLOCK_ID = args.block_id
    REPEAT_IDX = args.repeat_idx

    DATA_PATH = DATASETS[DATASET]

    INPUT_TYPE = (
        "messy"
        if DATASET == "perturbed"
        else "clean"
    )

    FORMULA = (
        "hidden"
        if DOC_ID == "closed_book"
        else "given"
    )

    CONDITION_ID = f"{TOOL}-{INPUT_TYPE}"

    if args.pilot_rerun:

        if DOC_ID != "closed_book" or TOOL != "tool":
            parser.error(
                "Pilot rerun requires closed_book and tool."
            )

        DATASET = "pilot"
        INPUT_TYPE = "clean"
        FORMULA = "hidden"
        CONDITION_ID = "hidden-tool-clean"

        pilot_path = (
            RUNS_DIR / "pilot_20_raw_responses.jsonl"
        )

        df = load_pilot_data(pilot_path)

        RUNS_PATH = (
            RUNS_DIR / "pilot_rerun_20.jsonl"
        )

    else:

        df = load_data(DATASET)

        RUNS_PATH = (
            RUNS_DIR / "full_experiment.jsonl"
        )

    if args.output is not None:
        RUNS_PATH = args.output

    if args.record_id is not None:

        selected = df[
            df["record_id"].astype(str) == args.record_id
        ].copy()

        if len(selected) != 1:
            parser.error(
                f"Expected exactly one record for "
                f"--record-id {args.record_id}, "
                f"found {len(selected)}."
            )

    else:

        selected = df.head(args.limit)

    print("\nExperiment configuration")
    print("-" * 50)
    print(f"Dataset:       {DATASET}")
    print(f"Document:      {DOC_ID}")
    print(f"Tool:          {TOOL}")
    print(f"Condition:     {CONDITION_ID}")
    print(f"Block:         {BLOCK_ID}")
    print(f"Repeat:        {REPEAT_IDX}")
    print(f"Model:         {MODEL}")
    print(f"Selected:      {len(selected)}")
    print(f"Output:        {RUNS_PATH}")
    print(f"Dry run:       {args.dry_run}")

    if args.dry_run:

        for _, row in selected.iterrows():

            record = row.to_dict()

            prompt = (
                record.get("prompt")
                or build_prompt(record)
            )

            print("\n" + "=" * 60)
            print(f"Record: {record['record_id']}")
            print("=" * 60)
            print(prompt)

        print("\nDry run complete. No API calls made.")
        return

    completed = load_completed_runs()

    client = create_client()

    new_runs = 0
    skipped = 0
    failed = 0
    consecutive_service_failures = 0

    for _, row in selected.iterrows():

        record = row.to_dict()

        record_id = str(record["record_id"])

        key = make_run_key(record_id)

        if key in completed:

            skipped += 1
            continue

        print(
            f"\nRunning {record_id} "
            f"[{DOC_ID}, {TOOL}, repeat={REPEAT_IDX}]"
        )

        log_entry = run_one(record)

        if (log_entry["api_status"] != "success"
                or log_entry["response_status"] != "completed"):
            failed += 1
            error = log_entry.get("error") or {}
            rejected = (error.get("code") == "invalid_prompt"
                        or "invalid_prompt" in (error.get("message") or ""))
            fatal = is_fatal_error(log_entry)
            # Stop on sustained infrastructure failure rather than consume
            # the entire matrix during an outage. Rejections are not outages.
            if log_entry["api_status"] != "success" and not rejected:
                consecutive_service_failures += 1
            else:
                consecutive_service_failures = 0
            outage = consecutive_service_failures >= 5
            log_entry["terminal_failure"] = not (fatal or outage)
            append_log(log_entry)
            print(f"Failed record: {record_id}; error: {error}")
            if fatal or outage:
                print("Stopping: fatal error or five consecutive service failures.")
                raise SystemExit(1)
            completed.add(key)
            print("Failure logged; continuing to next record.")
            continue

        consecutive_service_failures = 0
        log_entry["terminal_failure"] = False
        append_log(log_entry)
        completed.add(key)

        new_runs += 1

        print(
            f"PhenoAge: "
            f"{log_entry.get('parsed_phenoage')}"
        )

        print(
            f"Used code tool: "
            f"{log_entry.get('used_code_tool')}"
        )

        print(
            f"Duration: "
            f"{log_entry.get('duration_seconds')} s"
        )

    print("\nRun summary")
    print("-" * 50)
    print(f"Selected:  {len(selected)}")
    print(f"New runs:  {new_runs}")
    print(f"Skipped:   {skipped}")
    print(f"Failed:    {failed}")
    print(f"Output:    {RUNS_PATH}")

    if failed:
        print(f"Finished with {failed} failed records; all logged.")

if __name__ == "__main__":

    main()