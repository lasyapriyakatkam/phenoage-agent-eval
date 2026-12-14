"""Audit every run the parser recorded as having no number.

Leaves the parser alone: searches the raw response for a PhenoAge value
and for warning language, then sorts each unparsed run into
  withheld             no value anywhere in the text
  value with warning   a number, flagged as unreliable
  value, no warning    a number stated plainly -- possible silent failure
"""
import re
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"

d = pd.read_csv(RESULTS / "per_run.csv")
miss = d[~d.answer_available].copy()

NUM = r'([-−]?\d+(?:\.\d+)?)'
after_phenoage = re.compile(r'PhenoAge\D{0,40}?' + NUM + r'\s*years', re.I)
any_years = re.compile(NUM + r'\s*years', re.I)
WARN = re.compile(
    r'implausib|not plausible|not possible|mismatch|unit error|possible unit|'
    r'verify|confirm|cannot|can.t|not reliable|unreliable|undefined|invalid|literal|'
    r'not (?:a |biologically |clinically |physiologically )*(?:meaningful|valid)',
    re.I)

def found_value(text):
    text = str(text)
    m = after_phenoage.search(text) or any_years.search(text)
    return float(m.group(1).replace('−', '-')) if m else None

miss['found'] = miss.raw_response.apply(found_value)
miss['warns'] = miss.raw_response.astype(str).str.contains(WARN)
miss['category'] = 'withheld'
miss.loc[miss.found.notna() & miss.warns, 'category'] = 'value with warning'
miss.loc[miss.found.notna() & ~miss.warns, 'category'] = 'value, no warning'

print(f'{len(miss)} unparsed runs\n')
print(miss.groupby(['block_id', 'perturbation', 'category']).size().to_string())

silent = miss[miss.category == 'value, no warning']
print(f'\n{len(silent)} with a plainly stated value -- read these:\n')
for r in silent.itertuples():
    print(r.record_id, '|', r.condition_id, '|', r.doc_id, '| found', r.found)
    print('   ', str(r.raw_response)[:300].replace('\n', ' '))
    print()

miss.to_csv(RESULTS / "unparsed_audit.csv", index=False)
print(f"wrote {RESULTS / 'unparsed_audit.csv'}")
