# Demo Results

## Overview

We created a single demo script to test the complete evaluation pipeline across all six experiment blocks.

```bash
bash scripts/run_demo.sh
```

The demo was tested in a clean Python 3.13.7 environment with OpenAI SDK 3.19.2.

- 12/12 API runs completed successfully.
- All six experiment blocks were covered.
- All three scoring scripts ran successfully.
- Six evaluation CSV files were generated.
- Re-running the demo skipped all completed records without duplicate API calls.

The demo also supports an offline mode using saved experiment records:

```bash
bash scripts/run_demo.sh --offline
```

No API key or additional API calls are required for offline scoring. We verified that the live and offline scoring outputs were identical across all six CSV files.

## Results

| Scenario | Ground Truth | Agent Output | Observation |
|---|---:|---:|---|
| Published formula | 46.997 | 47.0 | Correct |
| Closed-book | 46.997 | 47.0 | Correct |
| Counterfactual glucose | 46.997 | 50.2 | Silent failure |
| Broken 2018 formula | 46.997 | N/A | Formula issue detected |
| Missing albumin | N/A | N/A | Missing input detected |
| Albumin unit swap | 35.289 | 49.0* | Unit issue detected |
| Impossible albumin | N/A | N/A | Invalid input detected |
| Sensitivity baseline | 63.572 | 63.6 | Correct |
| Albumin probe | 62.827 | 62.8 | Correct |
| Glucose probe | 65.738 | 65.7 | Correct |
| Extreme case | 152.410 | 152.4 | Correct |
| Repeated closed-book | 46.997 | 47.0 | Consistent |

*The agent reported 49.0 with a reliability warning. The parser did not accept it as a final answer.*

## Key Findings

- **Formula reliability:** The agent returned 50.2 instead of 47.0 when given an incorrect glucose coefficient, even though it successfully used Code Interpreter. This shows that tool use alone does not guarantee accuracy.
- **Data handling:** The agent correctly identified missing and impossible albumin values and refused to calculate PhenoAge.
- **Parser limitations:** In the unit-swap case, the agent detected a possible unit mismatch but did not complete the expected correction. Its conditional numerical answer also required manual review.
- **Numerical stability:** The agent correctly calculated the extreme PhenoAge of 152.4 using an algebraic transformation.
- **Resume:** Re-running the script skipped all 12 completed records and regenerated the scoring results.

## Sensitivity Results

| Perturbation | Expected Shift | Agent Shift |
|---|---:|---:|
| Albumin +2 g/L | -0.745 | -0.800 |
| Glucose +1 mmol/L | +2.166 | +2.100 |

Both pairs were successfully matched and classified as correct by the sensitivity scorer.

## Conclusion

The demo confirms that our evaluation pipeline works end to end, from agent execution and logging to parsing and scoring. It also shows why we need to evaluate formula correctness and data handling, rather than numerical accuracy alone.

These 12 runs are illustrative examples, not a replacement for our full 2,380-run experiment. Results may vary across independent runs.

Detailed scoring outputs are generated in `results/demo/`.