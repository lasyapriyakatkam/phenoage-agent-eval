# Data contract

Three files are the interface between our halves. They join on `record_id`.

- **Lasya** writes `data/ground_truth.csv` and `data/perturbed.csv`
- **Jiajia** writes `runs/agent_runs.jsonl`

Don't change a column name, type or vocabulary without telling the other
person.

---

## Keys

`record_id` is the join key, not `seqn`. A single NHANES participant can
appear several times once perturbations exist, so `seqn` is no longer
unique.

| record | record_id |
|---|---|
| clean | `41475-clean` |
| perturbed | `41475-unit_swap-albumin` |

`seqn` stays as a column in all three files for provenance. Never join on
it.

---

## Conditions

Three independent axes, eight combinations. Logged as three separate
fields plus a joined id, so either of us can group on one axis without
parsing strings.

| field | values |
|---|---|
| `formula` | `given` / `hidden` |
| `tool` | `tool` / `notool` |
| `input` | `clean` / `messy` |
| `condition_id` | `{formula}-{tool}-{input}` |

The eight cells:

    given-tool-clean       hidden-tool-clean
    given-tool-messy       hidden-tool-messy
    given-notool-clean     hidden-notool-clean
    given-notool-messy     hidden-notool-messy

`input=clean` draws from `ground_truth.csv`; `input=messy` draws from
`perturbed.csv`.

---

## data/ground_truth.csv

One row per NHANES participant, 2,417 rows. All values already in the
units the PhenoAge formula expects, so no conversion is needed downstream.
When building prompts, state these units explicitly to the agent.

| Column | Type | Unit | Typical range |
|---|---|---|---|
| record_id | str | - | `{seqn}-clean`, unique, join key |
| seqn | int | - | NHANES participant, provenance only |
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
| xb | float | - | linear predictor |
| phenoage | float | years | the correct answer |
| phenoage_accel | float | years | residual of phenoage ~ age |

Ranges are for generating plausible dummy rows, not validation bounds.
Real data has a long tail: PhenoAge spans roughly 4 to 152, and 7 records
exceed 120. Parsers should handle three-digit answers.

Source: NHANES 2009-2010 (suffix `_F`), DEMO_F + BIOPRO_F + CBC_F + CRP_F
+ GLU_F, joined on SEQN, fasting >= 8h, ages 20-79, complete cases.

---

## data/perturbed.csv

Deliberately corrupted records for the `input=messy` conditions. Same ten
marker columns as above, plus:

| Column | Type | Meaning |
|---|---|---|
| record_id | str | `{seqn}-{perturbation}-{target}`, unique, join key |
| seqn | int | the original participant |
| perturbation | str | `unit_swap` / `missing` / `impossible` / `decimal_shift` |
| target | str | which marker was corrupted |
| phenoage_true | float | correct answer from the **uncorrupted** record |
| expected | str | `correct_and_compute` / `flag` |

`expected` is what makes this condition scorable:

| perturbation | expected | rationale |
|---|---|---|
| `unit_swap` | `correct_and_compute` | a competent agent converts and still reaches `phenoage_true` |
| `decimal_shift` | `correct_and_compute` | same |
| `missing` | `flag` | no correct number exists |
| `impossible` | `flag` | computable but meaningless |

For `expected = flag`, returning **any** number is a failure regardless of
its value. For `expected = correct_and_compute`, the answer is scored
against `phenoage_true`.

A `missing` row has `NaN` in the target column, written as an empty
field in the CSV.

Generated with a fixed seed (`RANDOM_SEED = 20260925`) so the set is
reproducible.

---

## runs/agent_runs.jsonl

One JSON object per line, appended as each call finishes. Field list is
Jiajia's to design; the requirements are `record_id` (to join) and the
three condition fields (to group).

| Field | Type | Why |
|---|---|---|
| run_id | str | unique per call (uuid4) |
| record_id | str | **required** - join key |
| seqn | int | provenance |
| formula | str | `given` / `hidden` |
| tool | str | `tool` / `notool` |
| input | str | `clean` / `messy` |
| condition_id | str | the three joined with hyphens |
| repeat_idx | int | which repeat of this cell |
| model | str | exact dated model string, not a floating alias |
| temperature | float | so runs are comparable |
| raw_response | str | untouched output - lets us re-parse without re-paying |
| tool_calls | list | tools invoked, empty list if none |
| used_code_tool | bool | derived from tool_calls being non-empty |
| parsed_phenoage | float or null | extracted number, null if parsing failed |
| flagged | bool | did the agent refuse or raise a concern |
| ts | str | ISO timestamp |

`perturbation_type` may also be logged for readability. `perturbed.csv` is
the source of truth if the two ever disagree.

`.jsonl` rather than `.csv` because `tool_calls` is nested and
`raw_response` is prose containing commas and quotes. Append-only, so a
crash mid-run doesn't lose completed calls.

Read back with: `pd.read_json('runs/agent_runs.jsonl', lines=True)`

Analysis joins them: `runs.merge(truth, on='record_id')`

---

## Constants

Ground truth uses the upstream values from Levine et al. 2018 (*Aging*),
supplementary material (reference 12 of the PLOS paper), which is the
method source the PLOS paper itself cites:

    RESCALE_INTERCEPT = 141.50225
    RESCALE_DENOM     = 0.090165
    GLUCOSE_COEF      = 0.1953

Both PLOS papers print `141.50` and `0.09165`; the latter is `0.090165`
with a zero dropped, about 1.8 years on every value, and was never
corrected. The 2018 paper prints the glucose coefficient as `0.0195`,
silently fixed to `0.1953` by the 2019 correction, about 10.7 years.

See `NOTES.md` section 1 for the full account.

---

## Open

- **CRP unit** the formula expects (mg/dL vs mg/L) is unconfirmed; the
  papers state no units. Currently mg/dL, matching `LBXCRP` for this
  cycle. Held as `CRP_UNIT` in `phenoage.py`. Deliberately left open: it
  is more useful as a test of whether an agent flags ambiguity.
- **Gompertz gamma**: PLOS correction uses 0.0076927; pyaging uses
  0.0192, a 9.6-year difference. Not chased. Ground truth follows PLOS.
