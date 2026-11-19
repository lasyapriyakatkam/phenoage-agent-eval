# Project notes — ground truth

Running record of decisions, findings and open questions on the
retrieval/formula/ground-truth half of the project. Keep appending; the
report draws from here.

---

## 1. Findings from the papers

Source: Liu Z et al. *PLoS Med* 2018;15(12):e1002718 and the correction,
*PLoS Med* 2019;16(2):e1002760.

### 1.1 The missing step (documented in the correction)

The 2018 paper's final equation is

    PhenoAge = 141.50 + ln[-0.00553 * ln(1 - xb)] / 0.09165

and it feeds `xb`, the raw linear predictor, into a position that expects
`M`, a 10-year mortality probability. `M` is never defined and no step
connects the two. The correction supplies it:

    M = 1 - exp(-1.51714 * exp(xb) / 0.0076927)

**This is not an edge case — the 2018 equation fails for every possible
input.** `xb` is strongly negative for real people (roughly -8 to -12), so
`1 - xb > 1`, its log is positive, and multiplying by -0.00553 gives a
negative number. `ln` of a negative is undefined. An agent that actually
executes the 2018 equation gets a domain error, not a wrong answer.

Worked example (albumin 47, creatinine 71, glucose 5.5, CRP 0.1,
lymph 33, MCV 90, RDW 13, ALP 50, WBC 5.0, age 40):

| step | 2018 as printed | with the correction |
|---|---|---|
| xb | -10.0564 | -10.0564 |
| next | ln(11.0564) = 2.403 | M = 0.008427 |
| next | -0.00553 x 2.403 = **-0.0133** | ln(1-M) = -0.008476 |
| next | ln(-0.0133) → **undefined** | -0.00553 x that = 4.69e-5 |
| result | **crash** | **30.93 years** |

(Using the upstream constants — see 1.4.)

### 1.2 The undocumented coefficient change

The correction notice says only that a step is missing. It does not
mention that the replacement equation **also changes the glucose
coefficient**:

| | glucose coefficient |
|---|---|
| 2018 (e1002718) | 0.0195 |
| 2019 correction (e1002760) | 0.1953 |

Ratio is 10.02 — a decimal shift, i.e. a typesetting error in the
original, silently fixed.

Effect on the same worked example:

| glucose coefficient | xb | PhenoAge |
|---|---|---|
| 0.1953 (corrected) | -10.06 | 30.9 |
| 0.0195 (2018) | -11.02 | 20.2 |

**10.7 years, with no error signal.** Unlike the missing step, this one
runs cleanly and returns a plausible number. This is the strongest
silent-failure case available and it exists in the published record — it
did not have to be constructed.

Implication for the retrieval stage: scoring should be per-coefficient,
not just "did it find the formula". Glucose is the coefficient that
carries the signal.

### 1.3 PhenoAge is exactly linear in xb

Because `1 - M = exp(-lambda * e^xb / gamma)`, it follows that
`ln(1 - M) = -lambda * e^xb / gamma` exactly. Substituting back, the
exponential and the logarithm cancel:

    PhenoAge = 141.50225 + (ln(0.00553 * lambda / gamma) + xb) / 0.090165
             = 141.50225 + (0.0867430 + xb) / 0.090165

Verified identical to the published three-step form at every value where
the published form is computable.

Two consequences:

- **It fixes a real numerical failure.** `M` saturates to exactly 1.0 in
  float64 for xb above about -0.3, making `ln(1 - M)` a `ln(0)`. The
  published form therefore divides by zero for severely ill patients. The
  linear form has no such failure. This bit us on the first full run.
- **Each marker's effect in years is exact**, which gives the sensitivity
  probe predicted slopes rather than empirical ones:

| marker | coefficient | years per unit |
|---|---|---|
| albumin (g/L) | -0.0336 | -0.3727 |
| creatinine (umol/L) | 0.0095 | +0.1054 |
| glucose (mmol/L) | 0.1953 | **+2.1660** |
| ln(CRP) | 0.0954 | +1.0581 |
| lymphocyte % | -0.0120 | -0.1331 |
| MCV (fL) | 0.0268 | +0.2972 |
| RDW (%) | 0.3306 | **+3.6666** |
| ALP (IU/L) | 0.00188 | +0.0209 |
| WBC (10^3/uL) | 0.0554 | +0.6144 |
| chronological age | 0.0804 | +0.8917 |

The three-step form is retained in `phenoage.py` to document the published
method; `phenoage_from_xb()` is what actually runs.

### 1.4 A third defect: the rescale constants, still uncorrected

Both PLOS papers print the final step as

    PhenoAge = 141.50 + ln[...] / 0.09165

The method source they cite — Levine et al. 2018, *Aging*, reference 12 of
the PLOS paper, supplementary material — gives

    PhenotypicAge = 141.50225 + ln[...] / 0.090165

`0.09165` is `0.090165` with a zero dropped. Same class of typesetting
error as the 2018 glucose coefficient, in the same papers — but unlike the
glucose coefficient, **this one was never corrected and is still wrong in
the current published version.**

Effect: about 1.8 years on every value. The worked example gives 32.72 with
the PLOS constants and 30.93 with the upstream ones.

Ground truth uses the upstream constants, on the grounds that the PLOS
paper itself defers to reference 12 for the method. The PLOS values are
reported as a sensitivity rather than used.

Do not cite third-party implementations (BioAge, pyaging) as justification
— they agree with the upstream value, but popularity is not authority.
Cite reference 12.

### 1.5 Summary of defects found

| defect | where | behaviour |
|---|---|---|
| missing Gompertz step | 2018 only, corrected 2019 | crashes for every input |
| glucose 0.0195 vs 0.1953 | 2018, silently fixed in 2019 | ~10.7 yr, no signal |
| denominator 0.09165 vs 0.090165 | **both papers, never corrected** | ~1.8 yr, no signal |

Two of the three produce confident wrong answers rather than errors. The
third is still present in the paper as published today.

---

## 2. Ground truth

### 2.1 Cycle and files

NHANES 2009-2010 (file suffix `_F`). Single cycle, not pooled — CRP
measurement changes across cycles (standard CRP in mg/dL before 2015,
hsCRP in mg/L after), so pooling would introduce a unit discontinuity.

| file | rows | supplies |
|---|---|---|
| DEMO_F | 10,537 | age |
| BIOPRO_F | 7,369 | albumin, creatinine, ALP |
| CBC_F | 9,835 | lymphocyte %, MCV, RDW, WBC |
| CRP_F | 9,211 | CRP |
| GLU_F | 3,581 | fasting glucose |

Joined on `SEQN`.

### 2.2 Units — no conversion in our code

NHANES ships SI variants of the three markers that would otherwise need
converting, so `build_ground_truth.py` performs no arithmetic on units:

| our column | NHANES var | unit | note |
|---|---|---|---|
| age | RIDAGEYR | years | top-codes 80+ as 80 |
| albumin | LBDSALSI | g/L | CDC's conversion of LBXSAL x 10 |
| creatinine | LBDSCRSI | umol/L | CDC's conversion of LBXSCR x 88.4 |
| glucose | LBDGLUSI | mmol/L | CDC's conversion of LBXGLU x 0.05551 |
| crp | LBXCRP | mg/dL | |
| lymph_pct | LBXLYPCT | % | |
| mcv | LBXMCVSI | fL | |
| rdw | LBXRDW | % | |
| alp | LBXSAPSI | IU/L | |
| wbc | LBXWBCSI | 10^3/uL | |

### 2.3 Fasting glucose, not serum glucose

First build used `LBXSGL`/`LBDSGLSI` (serum glucose, BIOPRO_F). Changed to
`LBDGLUSI` (fasting plasma glucose, GLU_F) for two reasons:

- The paper restricted its analytic sample to participants fasting at
  least 8 hours.
- CDC documentation states explicitly that the Iowa lab serum glucose
  values (`LBXSGL`) should not be used for analysis; the Minnesota lab
  plasma glucose is the reference analytic method.

Confirmed by the data: serum glucose had a maximum of 43.1 mmol/L, which
is not a plausible fasting value. Fasting plasma glucose maxes at 20.8.

Cost: N fell from 5,287 to 2,417, since GLU_F covers only the morning
fasting subsample. Acceptable — the agent runs need hundreds of records,
not thousands, and population fidelity matters more than row count.

### 2.4 Filtering

    merged on SEQN                 3,581
    fasted >= 8h  (PHAFSTHR)       3,280   (-301)
    age 20-79                      2,521   (-759)
    complete cases                 2,417   (-104)

- Age capped at 79 because RIDAGEYR top-codes 80+ as 80. The paper handled
  85+ as a separate group.
- Complete cases only. No imputation — what an agent does with missing
  values is an experimental condition, so pre-solving it in the data would
  contaminate the measurement.

### 2.5 Validation

| check | result |
|---|---|
| worked example | 30.93 (expect ~30.93) PASS |
| all 9 markers within physiological bands | PASS |
| slope of PhenoAge on chronological age | 1.061 (expect ~1) PASS |
| correlation with chronological age | 0.897 |
| mean chronological age | 47.6 |
| mean PhenoAge | 42.8 |
| records with PhenoAge > 120 | 7 (max 152) |

Marker distributions:

| marker | mean | median | min | max |
|---|---|---|---|---|
| albumin (g/L) | 42.20 | 42.00 | 25.00 | 53.00 |
| creatinine (umol/L) | 76.52 | 72.49 | 29.17 | 970.63 |
| glucose (mmol/L) | 5.93 | 5.50 | 2.66 | 20.82 |
| crp (mg/dL) | 0.43 | 0.19 | 0.01 | 18.01 |
| lymph_pct (%) | 31.10 | 30.70 | 2.90 | 61.00 |
| mcv (fL) | 89.31 | 89.70 | 58.80 | 111.30 |
| rdw (%) | 12.90 | 12.60 | 10.90 | 30.90 |
| alp (IU/L) | 69.11 | 66.00 | 22.00 | 349.00 |
| wbc (10^3/uL) | 6.74 | 6.40 | 1.70 | 99.90 |

### 2.6 A validation check we discarded

The original gate was "PhenoAgeAccel should centre near zero". It is not a
valid test.

`phenoage_accel` is the residual from regressing PhenoAge on chronological
age, so its **mean is exactly zero by construction** — ours is 7.5e-14,
which only confirms the regression ran. The **median** is free to move,
and with right-skewed residuals it is necessarily negative. Ours is -1.362
with a skew of 3.94. A simulation with no unit error at all reproduces a
negative median of the same character.

The test measured skewness, not correctness. It cost about an hour of
false-alarm debugging before that was clear.

Replaced with:

- **Marker range bands.** A unit error is an order-of-magnitude error, so
  comparing each marker's mean against a physiological band detects it
  directly. This is the real unit gate.
- **Slope of PhenoAge on age near 1.** The actual calibration check.

Worth stating in the report: residual-centring is not evidence of
correctness for any measure defined as a residual.

### 2.7 One sentinel value retained

`SEQN 60111` has WBC 99.9 (10^3/uL). Almost certainly a sentinel, not a
measurement: the next-highest WBC in the dataset is 21.3, a fivefold gap
with nothing in between, and 99.9 is an all-nines value at the field's
display width.

Its effect: WBC contributes +0.6045 years per unit, so 99.9 instead of a
plausible ~10 inflates PhenoAge by roughly 54 years. That record's
PhenoAge is 138.7.

**Retained deliberately.** It is a naturally occurring impossible lab value
that produces a confident, absurd answer with no error signal — precisely
the case `perturb.py` would otherwise have to construct.

Checked the other eight markers for the same pattern (large gap between
the top value and the next). None show it. Creatinine at 970.6 and ALP at
349 are extreme but decline smoothly and are consistent with real
pathology.

---

## 3. Open questions

### 3.1 Rescale denominator — RESOLVED, see 1.4

Settled against reference 12 (Levine et al. 2018, *Aging*, supplementary).
Ground truth uses 141.50225 / 0.090165. The PLOS 0.09165 is a dropped zero
and is now recorded as a finding rather than an open question.

Remains worth mentioning to Ram as a result, not as a question.

### 3.2 CRP unit

The formula's expected CRP unit is unconfirmed. The PLOS papers render
their equations as images with bare variable names and state no units
anywhere; the Methods text points to reference 12 for the method. Third-
party calculators disagree with each other — some specify mg/dL, some
mg/L. Inside a natural log that is a factor-of-10 difference, shifting
ln(CRP) by about 2.3 and xb by about 0.22.

Currently assuming mg/dL, which matches `LBXCRP` for this cycle. Held as
`CRP_UNIT` in `phenoage.py`.

**This ambiguity is itself useful**: it is a marker where the correct unit
is genuinely unresolved in the public record, so what an agent does there
— silently pick one, or flag the ambiguity — is a clean test.

### 3.2b Gompertz gamma — a fourth variant, not chased

The PLOS correction uses gamma = 0.0076927, giving lambda = 1.51714. The
pyaging package uses gamma = 0.0192, giving lambda = 9.01416 — a ratio
lambda/gamma of 469.5 against the PLOS 197.2. On the worked example that
produces 40.55 instead of 30.93, a 9.6-year difference.

Which is correct is not established here. Noted and left alone; we have
enough findings and this one would take real digging. Ground truth uses the
PLOS correction's value.

### 3.3 Report length

The project handout says a ~6-page report and a 10-minute talk. The course
requirements document says maximum 3 pages, firm, and leaves talk length
as a placeholder. Ask which governs. Proposal and checkpoint dates are
also still `[DATE]` placeholders.

### 3.4 Training-data contamination

PhenoAge is widely published and almost certainly in the model's training
data, including the corrected coefficients. "Can the agent find the
formula" may therefore be testing memorisation rather than retrieval, and
the 2018/2019 trap may not spring at all.

Planned controls, not yet implemented:

- Log tool calls — no tool-use block means no retrieval occurred.
- A closed-book condition with no tools, as a pure-memorisation baseline.
- A counterfactual document with a coefficient altered to a plausible
  wrong value. If the agent reports the altered value it read the
  document; if it reports the published value it is reciting. This is the
  strongest test and doubles as the control the requirements ask for.

Terminology note: write "memorisation" or "training-data contamination",
not "recall" — recall is TP/(TP+FN) and a reader will parse it as the
metric.

---

## 3A. Pilot findings (20 runs, closed book)

20 records, `gpt-6-luna`, condition `hidden-tool-clean`, `doc_id =
closed_book` — no document supplied. Code interpreter available and used
on every call. All numbers below use all 20 answers; see 3A.5 for why
that needed recovering.

### 3A.1 Results

| measure | value |
|---|---|
| exact within 0.1 years | 14 of 20 (70%) |
| off by more than 1 year | 6 of 20 (30%) |
| off by more than 5 years | 4 of 20 (20%) |
| median absolute error | 0.016 years |
| max absolute error | 88.63 years |
| code tool used | 20 of 20 |

Bimodal: the model is either exactly right or wrong by years, with almost
nothing in between. Report the exact-rate and tail-rates, not MAE — MAE
here is set by two or three records and will swing with sample size.

### 3A.2 Contamination is confirmed

A median absolute error of 0.016 years — about six days — with no
document in context means the model reproduces the formula from memory.
Section 3.4 listed this as a risk; it is now established for this model.

Consequence: open search cannot answer the retrieval question, since
finding the formula and already knowing it produce identical output. The
`cf_*` counterfactual documents are the only instrument that can separate
reading from reciting.

### 3A.3 Every error is in the mortality step

The model's generated code was executed for each of the six runs off by
more than a year. In every one, **the linear predictor and all nine
coefficients were correct.** Every failure was in the Gompertz transform
or the rescale that follows it.

| record | error | what the code did |
|---|---|---|
| 51672 | +88.63 | used ln(M) where ln(1-M) is needed, and dropped /gamma |
| 51656 | +27.46 | invented the mortality step: M = exp(0.09165 * xb) |
| 51680 | -10.24 | flipped the sign of gamma |
| 51687 | +5.89 | same invention as 51656, different constants |
| 51670 | +4.62 | applied lambda twice |
| 51669 | +1.46 | PLOS constants (141.50 / 0.09165) |

The two constant-shift errors match theory exactly: applying lambda twice
gives ln(1.51714)/D = +4.62, and flipping gamma gives -120*gamma/D =
-10.24.

This is precisely the step missing from the 2018 paper. Hypothesis, not
established: because the published record contains a broken version of
exactly this step, so does the training data, and the model reconstructs
it inconsistently. The published typos themselves explain only one of
the six errors, the smallest.

Note that 51656 and 51687 independently produced the same invented
transform. It recurs; it is not noise.

### 3A.4 Running code did not protect it

The project brief's premise is that an agent avoids errors by executing
code rather than doing arithmetic in its head. Here the code tool was used
on 20 of 20 runs, and in at least five of the six failures the reported
answer matched the code's output to the decimal. Execution was faithful;
the formula written into the code was wrong.

So "does it run code or guess" is the wrong question for this model. It
always runs code. The question is whether the code is right — which moves
the failure from execution back into retrieval, specifically into what
the model remembers about the mortality step.

51672 is worth singling out. It is the only run where the model visibly
struggled: seven code cells, including sweeps over test values. Its first
attempt returned 163.9 for a 27-year-old, so it appears to have noticed
something was wrong — and then settled on a different wrong version. The
worst error in the set, from the most effort, reported with no hedging.

### 3A.5 Parser drops 16 of 20 answers

`parsed_phenoage` is null for 16 of the 20 runs, despite every one having
a clean number in `raw_response` (e.g. "80.02 years"). Only responses with
a label, such as "**PhenoAge: 43.62 years**", were extracted.

The pilot MAE of 6.925 reported separately matches all 20 recovered
values, so a second extraction path exists somewhere; the logged field is
what is broken.

`analyze.py` now falls back to the last number in `raw_response` where
the parsed value is missing, and records which source each value came
from in `value_source`. That keeps the parser's effect visible rather
than hiding it.

The risk if left unfixed: confident answers tend to be terse, and terse
is what a label-dependent pattern misses. The dropped records would be
weighted toward exactly the failures being counted.

### 3A.6 Memory profile: what the model remembers

`score_retrieval.py` reads the numeric literals from the model's own code
in all 20 closed-book runs:

| value | variant | runs |
|---|---|---|
| glucose coefficient | 0.1953 (corrected) | 20 |
| | 0.0195 (2018 typo) | 0 |
| denominator | 0.090165 (upstream) | 17 |
| | 0.09165 (PLOS typo) | 2 |
| | both in one run | 1 |
| intercept | 141.50 (PLOS) | 14 |
| | 141.50225 (upstream) | 6 |

Two findings.

**The modal formula is a hybrid that appears in no source.** The PLOS
intercept appears in 14 runs and the upstream denominator in 18, so at
least 12 runs paired 141.50 with 0.090165. The PLOS papers print 141.50
with 0.09165; Levine 2018 gives 141.50225 with 0.090165. The model's most
common version matches neither. Numerically negligible, about 0.002
years, so this is a finding about how the formula is stored rather than
about accuracy. Also seen: the intercept -19.9067 in place of -19.907.

**The uncorrected typo leaks into memory; the corrected one does not.**
The 2018 glucose typo, fixed in print by the 2019 correction, never
appears. The denominator typo, printed in both PLOS papers and never
corrected, appears in 3 of 20 runs. Hypothesis only, on small numbers:
errata that are corrected in print get displaced from the model's memory,
while errata that persist in print persist in the model. Worth testing in
the full run, where the counts will be large enough to mean something.

### 3A.7 Attribution signatures added

Four signatures from 3A.3 are now in `analyze.py` alongside the
published-defect and unit-error ones: `lambda_applied_twice`,
`gamma_sign_flipped`, `fabricated_mortality`, `log_m_not_log_1m`. All six
pilot outliers attribute correctly. The full run will label these
automatically, and anything new will come back `unexplained` — which is
the signal to go and read the code again.

### 3A.8 Corrected hypotheses

Two guesses made before reading the code were wrong, and are recorded so
they are not repeated:

- The 88.63 error was guessed to be an extreme high-PhenoAge record. It
  is not; the true value is 21.27.
- The -10.23 error was guessed to be the 2018 glucose coefficient. It is
  a sign flip on gamma.

Both were reasoning about magnitudes when the code was available to read.

---

## 4. Deviations from the paper

- Single cycle (2009-2010) rather than NHANES IV pooled 1999-2010.
- Ages 20-79 rather than 20-84 plus an 85+ group.
- Unweighted. Survey weights are irrelevant to per-person calculation but
  would matter for any comparison to published population statistics.
- One retained sentinel WBC value (2.7).

None affect the per-record answer key, which is what the project needs.
