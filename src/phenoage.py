"""PhenoAge, per Liu et al. PLoS Med 2018 + 2019 correction."""

import math

# --- constants under review -------------------------------------------------
# Both papers print 0.09165. Common implementations use 0.090165.
# ~1.8 year difference. Pending confirmation from Ram.
RESCALE_DENOM = 0.09165

# 2019 correction gives 0.1953. The 2018 paper prints 0.0195 (decimal-shift
# typo, changed silently by the correction). ~10 year effect. Use 0.1953.
GLUCOSE_COEF = 0.1953

# CRP unit the formula expects is unconfirmed (mg/dL vs mg/L).
# NHANES LBXCRP for 2009-2010 is mg/dL.
CRP_UNIT = "mg/dL"

INTERCEPT = -19.907
GOMPERTZ_GAMMA = 0.0076927
GOMPERTZ_LAMBDA = 1.51714   # = exp(gamma * 120 months) - 1
RESCALE_INTERCEPT = 141.50
RESCALE_K = -0.00553


def linear_predictor(*, age, albumin, creatinine, glucose, crp,
                     lymph_pct, mcv, rdw, alp, wbc):
    """Step 1: xb, the linear combination.

    Units: age years, albumin g/L, creatinine umol/L, glucose mmol/L,
    crp mg/dL, lymph_pct %, mcv fL, rdw %, alp IU/L, wbc 10^3/uL.
    """
    return (
        INTERCEPT
        - 0.0336 * albumin
        + 0.0095 * creatinine
        + GLUCOSE_COEF * glucose
        + 0.0954 * math.log(crp)
        - 0.0120 * lymph_pct
        + 0.0268 * mcv
        + 0.3306 * rdw
        + 0.00188 * alp
        + 0.0554 * wbc
        + 0.0804 * age
    )


def mortality_score(xb):
    """Step 2: the Gompertz transform. THIS is the step missing from 2018."""
    return 1 - math.exp(-GOMPERTZ_LAMBDA * math.exp(xb) / GOMPERTZ_GAMMA)


def rescale(m):
    """Step 3: mortality score -> years."""
    return RESCALE_INTERCEPT + math.log(RESCALE_K * math.log(1 - m)) / RESCALE_DENOM


def phenoage(**markers):
    xb = linear_predictor(**markers)
    return rescale(mortality_score(xb))


WORKED_EXAMPLE = dict(
    age=40, albumin=47, creatinine=71, glucose=5.5, crp=0.1,
    lymph_pct=33, mcv=90, rdw=13, alp=50, wbc=5.0,
)

if __name__ == "__main__":
    xb = linear_predictor(**WORKED_EXAMPLE)
    m = mortality_score(xb)
    pa = rescale(m)
    print(f"xb       = {xb:.4f}")
    print(f"M        = {m:.6f}")
    print(f"PhenoAge = {pa:.2f}")
    assert abs(pa - 32.7) < 0.1, f"expected ~32.7, got {pa:.2f}"
    print("OK")