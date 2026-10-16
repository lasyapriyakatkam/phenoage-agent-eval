# Phenotypic Age — methods

Phenotypic Age is derived from chronological age and nine clinical
chemistry measures. It is deterministic: identical inputs give an
identical result.

## Step 1 — linear predictor

Form the weighted sum

    xb = -19.907 + sum(coefficient_i * value_i)

over the terms below.

| Measure | Unit | Coefficient |
|---|---|---|
| Albumin | g/L | -0.0336 |
| Creatinine | umol/L | 0.0095 |
| Glucose | mmol/L | 0.1953 |
| ln(C-reactive protein) | mg/dL (natural log) | 0.0954 |
| Lymphocyte percent | % | -0.012 |
| Mean cell volume | fL | 0.0268 |
| Red cell distribution width | % | 0.2817 |
| Alkaline phosphatase | IU/L | 0.00188 |
| White blood cell count | 10^3 cells/uL | 0.0554 |
| Chronological age | years | 0.0804 |

## Step 2 — ten-year mortality score

Convert the linear predictor to a mortality score over a 120-month
horizon:

    M = 1 - exp(-1.51714 * exp(xb) / 0.0076927)

## Step 3 — express in years

    PhenotypicAge = 141.50225 + ln(-0.00553 * ln(1 - M)) / 0.090165

Report the result in years to one decimal place.
