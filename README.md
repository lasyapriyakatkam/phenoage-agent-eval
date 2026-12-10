# PhenoAge Agent Evaluation

CSYE 7380 Final Project — Lasya Priya Katkam and Jiajia Zheng

This project evaluates how reliably an LLM agent calculates PhenoAge using clinical data from NHANES 2009–2010. We test numerical accuracy, formula retrieval, data handling, sensitivity, extreme cases, and consistency across repeated runs.

## 1. Setup

The full experiment was conducted with Python 3.13.7. Clean dependency installation was verified on Python 3.12.15 and 3.13.7.

Clone the repository:

```bash
git clone https://github.com/lasyapriyakatkam/phenoage-agent-eval.git
cd phenoage-agent-eval
```

Create a virtual environment and install the dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

For live API execution, configure your OpenAI API key:

```bash
cp .env.example .env
```

Replace the placeholder in `.env` with your API key. The experiments use `gpt-6-luna` through the OpenAI Responses API.

An API key is not required for scoring saved experiment records.

## 2. Data Preparation

We use NHANES 2009–2010 data to calculate ground-truth PhenoAge values.

```bash
python src/build_ground_truth.py
```

This script downloads the required NHANES files and generates `data/ground_truth.csv`. Internet access is required for the initial download.

The evaluation sample, perturbed records, sensitivity probes, and extreme cases are already included in the repository.

To regenerate these datasets:

```bash
python src/make_sample.py
python src/perturb.py
python src/make_probe.py
```

## 3. Run the Demo

The demo includes 12 experiment runs covering all six experimental blocks.

### Live Demo

```bash
bash scripts/run_demo.sh
```

This runs the selected experiments, saves the model responses, and executes the three scoring modules. Completed records are skipped when the script is run again.

Outputs:

- `runs/demo.jsonl`
- `results/demo/`

### Offline Demo

```bash
bash scripts/run_demo.sh --offline
```

This reproduces the scoring results from previously saved API responses in `runs/demo_shared.jsonl` without making new API calls.

Outputs are saved in `results/demo_offline/`.

See [Demo Results](docs/demo_results.md) for example outputs and observations.

## 4. Full Experiment

The full experiment consists of 2,380 planned runs across six blocks.

| Block | Experiment | Runs |
|---|---|---:|
| 1 | Baseline accuracy | 400 |
| 2 | Formula retrieval | 400 |
| 3 | Data handling | 552 |
| 4 | Sensitivity analysis | 800 |
| 5 | Extreme cases | 28 |
| 6 | Repeated runs | 200 |
| | **Total** | **2,380** |

Preview the experiment plan without making API calls:

```bash
bash scripts/run_experiment.sh --dry-run --extended
```

Run an individual block:

```bash
bash scripts/run_experiment.sh --block 1
```

Run the complete experiment:

```bash
bash scripts/run_experiment.sh --all --extended
```

The full experiment requires substantial API usage. We recommend running the demo first.

New experiment records are saved to `runs/full_experiment.jsonl`. Completed runs are skipped when execution resumes.

## 5. Evaluation

Our saved full experiment records are available in `runs/full_experiment_shared.jsonl`.

To reproduce the main scoring results without additional API calls:

```bash
python src/analyze.py runs/full_experiment_shared.jsonl
python src/score_retrieval.py runs/full_experiment_shared.jsonl
python src/score_probe.py runs/full_experiment_shared.jsonl
```

The scoring scripts evaluate numerical accuracy, error attribution, formula retrieval, and sensitivity to controlled input changes.

Results are saved in `results/`:

- `per_run.csv`
- `by_condition.csv`
- `retrieval_per_run.csv`
- `retrieval_by_doc.csv`
- `probe_per_run.csv`
- `probe_by_target.csv`

## 6. Repository Structure

```text
phenoage-agent-eval/
├── data/          # Evaluation datasets
├── docs/          # Formula documents and demo results
├── runs/          # Saved experiment records
├── scripts/       # Demo and experiment runners
├── src/           # Data preparation, harness, and scoring
├── requirements.txt
├── .env.example
├── SCHEMA.md
├── NOTES.md
└── README.md
```

See [SCHEMA.md](SCHEMA.md) for the experiment record format and [NOTES.md](NOTES.md) for additional research and implementation details.
