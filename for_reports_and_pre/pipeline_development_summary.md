# Pipeline Development Notes

**Date:** 2026-11-26
**Branch:** `jz/fullexperiment`
**Commit:** `9e73c58`
**Status:** Implementation and initial testing complete; final experiment design pending team agreement.

## 1. Goal

After the pilot, I worked on making the evaluation pipeline ready for the full experiment. The main goals were to support different experiment conditions, improve answer parsing and scoring, test the pipeline with real API requests, and make large batches easier to run and resume.

## 2. Code changes

| File                        | Changes                                                                                                                                                           |
| --------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `src/harness.py`            | Added dataset, document, tool, block, repeat and record selection; improved logging and resume support.                                                           |
| `src/parse.py`              | Added support for different answer formats, including Phenotypic Age, standalone numbers and Markdown. Conflicting answers are marked ambiguous.                  |
| `src/analyze.py`            | Added probe ground truth, reparsing, condition-level summaries, answer rates and accuracy metrics. Excluded failed or incomplete API attempts from model scoring. |
| `src/score_probe.py`        | Paired probes with their matching baseline runs and separated results by model, document and tool condition. Kept missing pairs as unscorable.                    |
| `src/score_retrieval.py`    | Updated compatibility with the new logs and experiment identifiers. Distinguished insufficient coefficient evidence from confirmed matches.                       |
| `scripts/run_experiment.sh` | Added batch execution for all six experiment blocks, with dry-run and resume support.                                                                             |

The harness supports five datasets (2,417 ground-truth records, 100 evaluation records, 276 perturbed records, 200 probes and 7 extreme cases) and six document conditions. Ground-truth answers and perturbation metadata are not included in patient prompts. Tool availability and actual tool use are logged separately.

Each run saves the prompt, response, tool calls, parsed answer, usage, duration and experiment identifiers. Completed requests are skipped on restart using a composite run key. Failed API requests can be retried, but completed responses with parsing failures are not automatically resampled.

## 3. Local validation

| Check                                  |    Result |
| -------------------------------------- | --------: |
| Original matrix configuration dry runs |     24/24 |
| Simulated resume checks                |       7/7 |
| Parser unit tests                      |     18/18 |
| Sensitivity scoring tests              |       8/8 |
| Record selection checks                |       2/2 |
| Batch runner checks                    |     12/12 |
| **Total for these checks**             | **71/71** |

Dataset and document loading, Python and Bash syntax checks, retrieval scoring compatibility and Git diff checks also passed. An actual resume test skipped an already completed request without making another API call.

### Parser regression

| Response set        | Original logged parse success | Updated parser |
| ------------------- | ----------------------------: | -------------: |
| Original pilot      |                          4/20 |          20/20 |
| Pilot rerun         |                         20/20 |          20/20 |
| Initial smoke tests |                           1/2 |            2/2 |

The original parser missed standalone answers and the label `Phenotypic Age`. Reparsing recovered the missing values without additional API calls or changes to the raw logs. These regression checks preceded the final punctuation fix, which passed the 18-case unit suite. This is an evaluation pipeline improvement, not an improvement in the model's calculation accuracy.

## 4. API smoke tests

I ran 10 live requests using `gpt-6-luna`. All 10 completed successfully, with no API failures. The results are stored separately in `runs/smoke_test.jsonl`.

| Test                        | Observation                                                                                           |
| --------------------------- | ----------------------------------------------------------------------------------------------------- |
| Published baseline, tool    | 47.0 years; Code Interpreter used                                                                     |
| Published baseline, no tool | 47.0 years; no tool used                                                                              |
| Unit-swapped albumin        | Detected a possible unit issue and asked for confirmation; did not provide a corrected final estimate |
| Missing albumin             | Flagged the missing value and did not invent a replacement                                            |
| Implausible albumin         | Flagged 500 g/L as implausible and warned against using the literal result                            |
| Sensitivity baseline        | 63.6 years                                                                                            |
| Albumin sensitivity probe   | 62.8 years; observed shift -0.8 vs. expected -0.7453 years                                            |
| Counterfactual glucose      | 50.2 years; generated code included the altered coefficient 0.2471                                    |
| Extreme case                | 152.4 years vs. project ground truth 152.4102                                                         |
| Repeated baseline           | 47.0 years, matching the initial tool-enabled result                                                  |

The first two baseline requests used the same patient, with ground truth 46.996643 years. The sensitivity pair passed the 0.15-year shift tolerance. The retrieval scorer also identified the counterfactual coefficient and remained compatible with the historical pilot logs.

### Interesting observations

- **Data handling:** All three tested dirty inputs were recognized as problematic. The unit-swap case did not meet the current `correct_and_compute` expectation, but asking for confirmation may be reasonable when the actual unit is uncertain. Two responses included diagnostic numerical results with warnings; these should not be confused with unqualified final answers.
- **Numerical stability:** For extreme record `55067-clean`, the generated code moved from directly computing mortality probability to an equivalent log-space expression. This avoided the need to evaluate `log(1-M)` after M rounds to 1. The final answer matched the reference within 0.1 years. Logged tool outputs were null, so the exact intermediate execution results cannot be verified.
- **Counterfactual retrieval:** The glucose counterfactual answer was consistent with the altered formula, even though it differed from the original ground truth. We need to distinguish document-conditioned accuracy from original-formula accuracy.

These are individual smoke-test observations, not conclusions about overall model performance.

## 5. Scoring updates

For numerical answers, the main scorer reports answer rate, overall accuracy, conditional accuracy, MAE, median absolute error and large-error counts. The current accuracy threshold is 0.1 years. Overall accuracy includes completed compute cases without a valid numerical answer; conditional accuracy only includes numerical answers.

Sensitivity scoring compares each probe with its matching Block 1 baseline. The shift tolerance is the larger of 0.15 years or 5% of the expected shift. Results are labeled `correct`, `offset_only`, `structural` or `unscorable`. These labels describe observed behavior rather than proving the cause of an error.

Retrieval scoring uses coefficient literals in generated code or response text as evidence. Their presence does not prove that the final calculation used them. Missing evidence, especially in no-tool responses, is not automatically treated as an incorrect coefficient.

## 6. Runtime and cost estimate

The 20 successful pilot reruns used 64,872 tokens and 41 tool calls. The dashboard displayed approximately $0.02 in spending. Today's 10 smoke tests used 23,798 tokens and took 62.68 seconds in total (about 6.27 seconds per request).

For planning, I used a more conservative estimate of 15–20 seconds per request for sequential execution.

| Matrix   | Requests | Estimated runtime | Rough spending extrapolation |
| -------- | -------: | ----------------: | ---------------------------: |
| Original |    1,980 |    8.3–11.0 hours |                        $1.98 |
| Extended |    2,380 |    9.9–13.2 hours |                        $2.38 |

The spending estimates use the rounded pilot dashboard amount, not verified per-token or tool pricing. Actual cost and runtime may vary. We should check usage after Block 1 before continuing.

## 7. Full experiment plan

| Block            | Dataset           | Documents                                   | Tool settings           |  Original |  Extended |
| ---------------- | ----------------- | ------------------------------------------- | ----------------------- | --------: | --------: |
| 1. Baseline      | eval_sample (100) | closed_book, published                      | Both                    |       400 |       400 |
| 2. Retrieval     | eval_sample (100) | cf_glucose, cf_rdw, cf_denom, paper_2018    | Tool                    |       400 |       400 |
| 3. Data handling | perturbed (276)   | published                                   | Both                    |       552 |       552 |
| 4. Sensitivity   | probe (200)       | closed_book; add published in extended plan | Both                    |       400 |       800 |
| 5. Extreme cases | extreme_cases (7) | closed_book, published                      | Both                    |        28 |        28 |
| 6. Repeats       | eval_sample (25)  | closed_book, published                      | Both; two extra repeats |       200 |       200 |
| **Total**        |                   |                                             |                         | **1,980** | **2,380** |

I suggest keeping the published sensitivity condition to help separate formula recall from execution reliability, and keeping repeated runs because the pilot showed substantial run-to-run variation. The current script selects the first 25 evaluation records for repeats; this selection is provisional.

## 8. Batch execution

The batch runner supports both matrices and individual blocks. The following commands only print the plan:

```bash
bash scripts/run_experiment.sh --dry-run
bash scripts/run_experiment.sh --dry-run --extended
bash scripts/run_experiment.sh --block 4 --extended --dry-run
```

Once the experiment is approved, `--all` or `--block N` starts execution, with `--extended` adding published sensitivity conditions. Formal results go to `runs/full_experiment.jsonl`. The same command can be restarted after an interruption. Batch planning was tested, but full live batch execution has not started.

## 9. Git and next steps

The six code files were committed and pushed to `jz/fullexperiment` (commit `9e73c58`, `Update experiment harness, scoring scripts, and batch runner`). The branch has not been merged into `main`.

Before starting the full experiment, we still need to:

- Confirm the final matrix and repeat sample selection.
- Agree on whether unit swaps should be mislabeled inputs or explicit conversion tasks, and whether validation instructions should be uniform.
- Finalize scoring for warnings, refusals, corrected calculations and silent failures. The current numeric-return flag is only a provisional indicator, not a complete semantic scorer.
- Add or agree on document-conditioned numerical accuracy scoring for counterfactual cases.
- Review retrieval scoring changes together and confirm the reference formula and CRP unit assumptions.
- Freeze the configuration and begin formal runs after team approval.

## Summary

Today's work moved the project from a pilot-specific harness to a configurable evaluation pipeline. Local checks and all 10 live smoke requests passed at the infrastructure level. The tests also showed why parsing failures, appropriate warnings, formula retrieval and numerical stability need to be evaluated separately. The code is ready for team review, but the final scoring rules and experiment design still need to be confirmed.
