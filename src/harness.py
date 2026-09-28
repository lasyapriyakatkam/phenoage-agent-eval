import os
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI


# Load .env from project root
env_path = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(env_path)

api_key = os.getenv("OPENAI_API_KEY")

if not api_key:
    raise RuntimeError("OPENAI_API_KEY not found.")

client = OpenAI(api_key=api_key)

MODEL = "gpt-5.6-luna"


DUMMY_RECORD = {
    "seqn": 100001,
    "age": 45.0,
    "albumin": 43.0,
    "creatinine": 80.0,
    "glucose": 5.2,
    "crp": 0.15,
    "lymph_pct": 30.0,
    "mcv": 90.0,
    "rdw": 13.0,
    "alp": 70.0,
    "wbc": 6.5,
}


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


def run_one(record):
    prompt = build_prompt(record)

    response = client.responses.create(
        model=MODEL,
        input=prompt,
    )

    print("SEQN:", record["seqn"])
    print("PROMPT:")
    print(prompt)
    print("\nRAW RESPONSE:")
    print(response.output_text)


if __name__ == "__main__":
    run_one(DUMMY_RECORD)