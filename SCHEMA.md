# Data contract

Two files are the interface between our halves. They join on `seqn`.

- **Lasya** writes `data/ground_truth.csv`
- **Jiajia** writes `runs/agent_runs.jsonl`

Don't change a column name or type without telling the other person.

---

## data/ground_truth.csv

One row per NHANES participant. All values already in the units the
PhenoAge formula expects — no conversion needed downstream. When building
prompts, state these units explicitly to the agent.

| Column | Type | Unit | Typical range |
|---|---|---|---|
| seqn | int | - | unique ID, join key |
| age | float | years | 20-79 |
| albumin | float | g/L | 35-50 |
| creatinine | float | umol/L | 50-110 |
| glucose | float | mmol/L | 4.0-7.0 |
| crp | float | mg/dL | 0.01-1.0 |
| lymph_pct | float | % | 20-45 |
| mcv | float | fL | 80-100 |
| rdw | float | % | 11.5-15 |
| alp | float | IU/L | 40-130 |
| wbc | float | 10^3/uL | 4-11 |
| phenoage | float | years | the correct answer |

Ranges are for generating plausible dummy rows, not validation bounds -
real data has outliers outside them.

Source: NHANES 2009-2010 (file suffix `_F`), DEMO_F + BIOPRO_F + CBC_F +
CRP_F, joined on SEQN.

---

## runs/agent_runs.jsonl

One JSON object per line, appended as each call finishes. Field list is
Jiajia's to design - the only requirement is a `seqn` field matching the
CSV above, so the two can be joined.

| Field | Type | Why |
|---|---|---|
| run_id | str | unique per call (uuid4) |
| seqn | int | **required** - join key |
| condition | str | which experimental setup produced this run |
| model | str | exact dated model string, not a floating alias |
| temperature | float | so runs are comparable |
| raw_response | str | untouched output - lets us re-parse without re-paying |
| tool_calls | list | tools invoked, empty list if none |
| used_code_tool | bool | derived from tool_calls being non-empty |
| parsed_phenoage | float or null | extracted number, null if parsing failed |
| ts | str | ISO timestamp |

`.jsonl` rather than `.csv` because tool_calls is nested and raw_response
is prose containing commas and quotes. Append-only, so a crash mid-run
doesn't lose completed calls.

Read back with: `pd.read_json('runs/agent_runs.jsonl', lines=True)`

Analysis joins them: `runs.merge(truth, on='seqn')`

---

## Open questions

- CRP unit the formula expects (mg/dL vs mg/L) - sources disagree, unresolved
- Rescale denominator: both papers print 0.09165, common implementations
  use 0.090165 - about a 1.8 year difference. Asking Ram.
- Glucose coefficient: use 0.1953 (2019 correction), NOT 0.0195 (2018).
  The correction changes this silently. ~10 year effect.
