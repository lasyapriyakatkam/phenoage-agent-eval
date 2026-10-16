"""PhenoAge, per Liu et al. PLoS Med 2018 + 2019 correction."""

import math

# Levine et al. 2018 (Aging), supplementary material — reference 12 of the
# PLOS paper, which is the method source the PLOS paper itself cites.
# Both PLOS papers print 141.50 / 0.09165; 0.09165 is 0.090165 with a zero
# dropped, same class of typo as the 2018 glucose coefficient. ~1.8 years.
RESCALE_INTERCEPT = 141.50225
RESCALE_DENOM = 0.090165

# 2019 correction gives 0.1953. The 2018 paper prints 0.0195 (decimal-shift
# typo, changed silently by the correction). ~10 year effect. Use 0.1953.
GLUCOSE_COEF = 0.1953

# CRP unit the formula expects is unconfirmed (mg/dL vs mg/L).
# NHANES LBXCRP for 2009-2010 is mg/dL.
CRP_UNIT = "mg/dL"

INTERCEPT = -19.907
GOMPERTZ_GAMMA = 0.0076927
GOMPERTZ_LAMBDA = 1.51714   # = exp(gamma * 120 months) - 1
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
    """Step 2: the Gompertz transform. THIS is the step missing from 2018.

    Saturates to exactly 1.0 in float for xb > ~-0.3. Kept for reporting;
    do not feed it to rescale() — use log_one_minus_m() instead.
    """
    return 1 - math.exp(-GOMPERTZ_LAMBDA * math.exp(xb) / GOMPERTZ_GAMMA)


def log_one_minus_m(xb):
    """ln(1 - M), computed directly. Exact, no cancellation."""
    return -GOMPERTZ_LAMBDA * math.exp(xb) / GOMPERTZ_GAMMA


def rescale(m):
    """Step 3: mortality score -> years. Unstable for M near 1; kept to
    document the published form."""
    return RESCALE_INTERCEPT + math.log(RESCALE_K * math.log(1 - m)) / RESCALE_DENOM


# The Gompertz transform and the log-rescale cancel: PhenoAge is exactly
# linear in xb. Verified identical to the published form wherever that form
# is computable.
_LINEAR_CONST = math.log(-RESCALE_K * GOMPERTZ_LAMBDA / GOMPERTZ_GAMMA)


def phenoage_from_xb(xb):
    """PhenoAge in years. Stable for all xb."""
    return RESCALE_INTERCEPT + (_LINEAR_CONST + xb) / RESCALE_DENOM


def years_per_unit(coefficient):
    """Effect of a one-unit change in a marker, in years."""
    return coefficient / RESCALE_DENOM


def phenoage(**markers):
    return phenoage_from_xb(linear_predictor(**markers))


WORKED_EXAMPLE = dict(
    age=40, albumin=47, creatinine=71, glucose=5.5, crp=0.1,
    lymph_pct=33, mcv=90, rdw=13, alp=50, wbc=5.0,
)

if __name__ == "__main__":
    xb = linear_predictor(**WORKED_EXAMPLE)
    pa = phenoage_from_xb(xb)
    print(f"xb       = {xb:.4f}")
    print(f"ln(1-M)  = {log_one_minus_m(xb):.6e}")
    print(f"PhenoAge = {pa:.2f}")
    print(f"glucose  = {years_per_unit(GLUCOSE_COEF):.3f} years per mmol/L")
    assert abs(pa - 30.93) < 0.1, f"expected ~30.93, got {pa:.2f}"
    print("OK")