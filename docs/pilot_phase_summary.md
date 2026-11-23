# Pilot Phase Research Notes

**Date:** November 23, 2026  
**Model:** `gpt-6-luna`  
**Condition:** `hidden-tool-clean`  
**Document:** `closed_book`

## 1. Pilot Overview

In this pilot, we wanted to see how accurately and consistently an LLM agent could calculate PhenoAge using the same patient data.

We also wanted to understand whether having access to Code Interpreter was enough to produce reliable results.

We tested 20 patient records from NHANES 2009–2010. Each record was run twice under the same named experimental condition, with Code Interpreter available and no reference document provided.

The ground truth was calculated using our own PhenoAge implementation (`src/phenoage.py`), based on the Levine/Liu formula.

For evaluation, we considered a result correct if its absolute error was within 0.1 years of the ground truth.

## 2. Pilot Results

| Metric                       | Original Run |       Rerun |
| ---------------------------- | -----------: | ----------: |
| Successful records           |           20 |          20 |
| Correct results (±0.1 years) |  14/20 (70%) | 17/20 (85%) |
| Mean Absolute Error (MAE)    |  6.925 years | 0.995 years |
| Median Absolute Error        |  0.016 years | 0.007 years |
| Error > 1 year               |            6 |           3 |
| Error > 5 years              |            4 |           2 |

The rerun had better overall accuracy, but individual results were not always consistent.

Comparing the two runs:

- **11 records** were correct both times.
- **6 records** were incorrect in the original run but correct in the rerun.
- **3 records** were correct in the original run but incorrect in the rerun.
- **9/20 records (45%)** changed by more than 1 year.
- **6/20 records (30%)** changed by more than 5 years.

The largest difference was **88.63 years** for record `51672-clean`, which changed from 109.90 to 21.27 years.

One interesting observation is that the model often produced either a very accurate result or a much larger error, rather than a small numerical difference.

## 3. Error Attribution: Four Example Cases

We looked more closely at four records by comparing the Python code generated during their Code Interpreter calls.

| Record        | Original Error | Rerun Error | Main Issue                                         |
| ------------- | -------------: | ----------: | -------------------------------------------------- |
| `51661-clean` |           0.03 |        8.99 | Incorrect Gompertz gamma                           |
| `51685-clean` |           0.00 |        9.03 | Incorrect Gompertz gamma                           |
| `51708-clean` |           0.00 |        1.59 | Incorrect rescaling denominator                    |
| `51672-clean` |          88.63 |        0.00 | Incorrect mortality transformation in original run |

### Case 1: Incorrect Gompertz Gamma (`51661`, `51685`)

Both records were calculated correctly in the original run but became incorrect in the rerun.

In the rerun, the model used:

```python
gamma = -0.00553
```

However, our reference implementation uses:

```python
GOMPERTZ_GAMMA = 0.0076927
RESCALE_K = -0.00553
```

The model appears to have confused the Gompertz gamma parameter with the rescaling constant.

The initial linear predictor (`xb`) was mostly consistent with our reference formula, but the mortality transformation used the wrong parameter.

This suggests that the main issue was formula implementation rather than arithmetic.

### Case 2: Incorrect Rescaling Denominator (`51708`)

This record was correct in the original run but had an error of approximately 1.59 years in the rerun.

The original run used:

```python
pheno = 141.50 + math.log(
    -0.00553 * math.log(1 - mort)
) / 0.090165
```

The rerun used:

```python
ph = 141.50 + math.log(
    -0.00553 * math.log(1 - mort)
) / 0.09165
```

Our reference implementation uses `0.090165`, while `0.09165` appears in the published PLOS formula.

This is an example of how different published formula constants can lead to different numerical results.

### Case 3: Incorrect Mortality Transformation (`51672`)

This was the largest error in the original pilot.

- Ground truth: approximately 21.27 years
- Original answer: 109.90 years
- Rerun answer: 21.27 years

The original run made seven Code Interpreter calls and tried several different calculations.

One of its formulas used:

```python
math.log(
    1 - math.exp(-1.51714 * math.exp(xb))
)
```

This expression was used incorrectly in the mortality-to-PhenoAge transformation.

The model also tried calculations using unrelated example values, but still returned a highly inaccurate final answer.

In the rerun, it used the expected Gompertz transformation and produced a result close to the ground truth.

This case shows that making more tool calls does not necessarily mean the model will find or correct its mistake.

## 4. What We Learned

A few things stood out from this pilot.

**First, using Code Interpreter does not guarantee a correct answer.**

The agent used Code Interpreter in all 20 successful reruns, but three results were still incorrect by more than one year. The tool executed the formulas the model provided, even when those formulas were wrong.

**Second, formula implementation seems to be an important source of errors.**

In the four cases we examined, the main problems appeared in the Gompertz mortality transformation or the final rescaling step. The initial `xb` calculations were generally close to the reference implementation.

**Third, the model's results can change noticeably between runs.**

Although the rerun improved overall accuracy from 70% to 85%, three previously correct records became incorrect. This suggests that a single successful run may not be enough to judge the reliability of an agent.

**Finally, some errors may be difficult to notice without ground truth.**

The model sometimes returned a normal-looking PhenoAge value after successfully executing Python code, even though the formula was incorrect. This is a potential _silent failure_: the process appears successful, but the final numerical result is wrong.

## 5. Limitations

This was only a small pilot with 20 records and two runs per record. We cannot use these results to estimate the model's overall failure rate or conclude that rerunning generally improves accuracy.

We inspected four selected cases in detail, so their error types may not represent every failure.

The two runs used the same named condition, but the complete API configuration has not yet been independently compared for every record.

Our ground truth follows the project's reference formula implementation. Some formula details, including the CRP unit assumption, still depend on our interpretation of the published sources.

The original pilot also had 16 values that were not parsed successfully in the historical logs. We recovered those values from the raw responses for comparison, so the original outputs should be considered when interpreting the results.

## 6. Files and References

- `data/ground_truth.csv` — NHANES ground truth (2,417 records)
- `runs/pilot_20_raw_responses.jsonl` — original pilot responses and tool calls
- `runs/pilot_rerun_20.jsonl` — rerun responses and tool calls
- `for_reports_and_pre/pilot_20_comparison.csv` — per-record accuracy comparison
- `src/phenoage.py` — reference PhenoAge calculation
- `src/build_ground_truth.py` — NHANES ground-truth generation
- `src/analyze.py` — experiment analysis script

**Main takeaway:** The agent was often very accurate, but it was not always consistent. The most interesting failures were not simple arithmetic mistakes. Instead, the model sometimes selected or implemented the wrong mathematical formula while still successfully using Code Interpreter.
