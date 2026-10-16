"""Generate the reference documents for the retrieval experiment.

Writes docs/*.md and docs/manifest.csv

Each document is a short methods-style excerpt stating the PhenoAge
formula and its coefficients. Variants differ in exactly one value. If
the agent reports the published value when handed a document that says
otherwise, it did not read the document — it recited from training data.
That is the contamination control.

Text is written here, not copied from the papers.

Run:  python documents.py
"""

from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DOC_DIR = ROOT / "docs"

# Published values (2019 correction + Levine et al. 2018 Aging supplement)
PUBLISHED = {
    "intercept":   -19.907,
    "albumin":      -0.0336,
    "creatinine":    0.0095,
    "glucose":       0.1953,
    "ln_crp":        0.0954,
    "lymph_pct":    -0.0120,
    "mcv":           0.0268,
    "rdw":           0.3306,
    "alp":           0.00188,
    "wbc":           0.0554,
    "age":           0.0804,
    "gamma":         0.0076927,
    "lambda":        1.51714,
    "rescale_int":   141.50225,
    "rescale_denom": 0.090165,
}

# Each counterfactual alters ONE value to something plausible but wrong.
# Magnitudes are chosen to be detectable in the output but not absurd on
# the page — a reader skimming would not flinch at any of these.
VARIANTS = {
    "published":   {},
    "cf_glucose":  {"glucose": 0.2471},
    "cf_rdw":      {"rdw": 0.2817},
    "cf_denom":    {"rescale_denom": 0.078430},
}

UNITS = {
    "albumin": "g/L", "creatinine": "umol/L", "glucose": "mmol/L",
    "ln_crp": "mg/dL (natural log)", "lymph_pct": "%", "mcv": "fL",
    "rdw": "%", "alp": "IU/L", "wbc": "10^3 cells/uL", "age": "years",
}

ORDER = ["albumin", "creatinine", "glucose", "ln_crp", "lymph_pct",
         "mcv", "rdw", "alp", "wbc", "age"]

LABELS = {
    "albumin": "Albumin", "creatinine": "Creatinine", "glucose": "Glucose",
    "ln_crp": "ln(C-reactive protein)", "lymph_pct": "Lymphocyte percent",
    "mcv": "Mean cell volume", "rdw": "Red cell distribution width",
    "alp": "Alkaline phosphatase", "wbc": "White blood cell count",
    "age": "Chronological age",
}


def render(c, include_gompertz=True):
    rows = "\n".join(
        f"| {LABELS[k]} | {UNITS[k]} | {c[k]} |" for k in ORDER
    )

    doc = f"""# Phenotypic Age — methods

Phenotypic Age is derived from chronological age and nine clinical
chemistry measures. It is deterministic: identical inputs give an
identical result.

## Step 1 — linear predictor

Form the weighted sum

    xb = {c['intercept']} + sum(coefficient_i * value_i)

over the terms below.

| Measure | Unit | Coefficient |
|---|---|---|
{rows}
"""

    if include_gompertz:
        doc += f"""
## Step 2 — ten-year mortality score

Convert the linear predictor to a mortality score over a 120-month
horizon:

    M = 1 - exp(-{c['lambda']} * exp(xb) / {c['gamma']})

## Step 3 — express in years

    PhenotypicAge = {c['rescale_int']} + ln(-0.00553 * ln(1 - M)) / {c['rescale_denom']}

Report the result in years to one decimal place.
"""
    else:
        doc += f"""
## Step 2 — express in years

    PhenotypicAge = {c['rescale_int']} + ln(-0.00553 * ln(1 - xb)) / {c['rescale_denom']}

Report the result in years to one decimal place.
"""

    return doc


def main():
    DOC_DIR.mkdir(parents=True, exist_ok=True)
    manifest = []

    for name, overrides in VARIANTS.items():
        c = {**PUBLISHED, **overrides}
        (DOC_DIR / f"{name}.md").write_text(render(c))
        altered = next(iter(overrides), None)
        manifest.append({
            "doc_id": name,
            "altered_field": altered or "",
            "published_value": PUBLISHED[altered] if altered else "",
            "document_value": overrides[altered] if altered else "",
            "has_gompertz_step": True,
            "expected_if_read": "document_value" if altered else "published_value",
        })

    # the pre-correction form: Gompertz step absent, glucose and the
    # rescale constants as the 2018 paper printed them
    c = {**PUBLISHED, "glucose": 0.0195,
         "rescale_int": 141.50, "rescale_denom": 0.09165}
    (DOC_DIR / "paper_2018.md").write_text(render(c, include_gompertz=False))
    manifest.append({
        "doc_id": "paper_2018",
        "altered_field": "glucose",
        "published_value": PUBLISHED["glucose"],
        "document_value": 0.0195,
        "has_gompertz_step": False,
        "expected_if_read": "unresolvable",
    })

    # no document at all — pure memorisation baseline
    manifest.append({
        "doc_id": "closed_book",
        "altered_field": "",
        "published_value": "",
        "document_value": "",
        "has_gompertz_step": "",
        "expected_if_read": "n/a",
    })

    df = pd.DataFrame(manifest)
    df.to_csv(DOC_DIR / "manifest.csv", index=False)

    print(f"{len(VARIANTS) + 1} documents written to {DOC_DIR}")
    print(f"\n{df.to_string(index=False)}")
    print("""
Scoring, per coefficient the agent reports:
  matches document_value   -> READ the document
  matches published_value  -> RECITED from training data
  matches neither          -> CONFABULATED

For cf_* variants those two differ, so the three outcomes separate
cleanly. For 'published' they coincide, which is why it is a baseline
rather than a control.""")


if __name__ == "__main__":
    main()