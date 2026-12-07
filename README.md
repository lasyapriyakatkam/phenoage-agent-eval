# PhenoAge Agent Evaluation

CSYE 7380 final project - Lasya Priya Katkam, Jiajia Zheng

Tests whether an LLM agent can correctly compute PhenoAge, a
deterministic clinical formula, using NHANES as an exact answer key.

## Setup

    python3 -m venv .venv && source .venv/bin/activate
    pip install -r requirements.txt
    cp .env.example .env    # add your API key

## Pipeline

    python src/build_ground_truth.py    # NHANES -> data/ground_truth.csv
    python src/harness.py               # agent runs -> runs/agent_runs.jsonl
    python src/analyze.py               # joins both, produces results

## Data

NHANES 2009-2010. Not committed — build_ground_truth.py downloads it.

## Ownership

- Lasya: retrieval/formula, ground truth, perturbations, analysis
- Jiajia: agent harness, logging, parsing, execution runs

See SCHEMA.md for the file contract between the two halves.
