"""Run-to-run variation on the block 6 repeat records.

For each of the 25 repeated records in each condition, count how many of
its 3 attempts (block 1 plus two repeats) were exact. Pure chance would
give mostly 2s and 3s; a pile-up at 0 means some records fail every time.

Run after analyze.py:  python repeat_variation.py
"""
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent

d = pd.read_csv(ROOT / "results" / "per_run.csv")
r = d[(d.doc_id == 'closed_book') & (d.perturbation == 'none')
      & (d.dataset == 'eval_sample')].copy()
rep = r.loc[r.block_id == 6, 'record_id'].unique()
r = r[r.record_id.isin(rep)]
r['exact'] = r.error.abs() <= 0.1

p = r.pivot_table(index=['record_id', 'condition_id'], columns='repeat_idx',
                  values='exact', aggfunc='first')
p['n_exact'] = p.sum(axis=1)

print(p['n_exact'].value_counts().sort_index())
print()
print(p[p['n_exact'] < 3].sort_values('n_exact'))
