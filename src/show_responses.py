"""Print sample raw responses and generated code for groups worth reading."""
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent

runs = {}
for line in open(ROOT / "runs" / "full_experiment_shared.jsonl"):
    if line.strip():
        r = json.loads(line)
        runs[r['run_id']] = r
per = pd.read_csv(ROOT / "results" / "per_run.csv")

def show(rows, title, n=3):
    print('=' * 80)
    print(f'{title}  ({len(rows)} total, showing {min(n, len(rows))})')
    for rid in rows.run_id.head(n):
        r = runs[rid]
        print('-' * 80)
        print(r['record_id'], '|', r.get('condition_id'), '|', r.get('doc_id'))
        print('RESPONSE:', (r.get('raw_response') or '')[:800])
        for t in r.get('tool_calls') or []:
            print('CODE:', (t.get('code') or '')[:800])

clean = per[(per.perturbation == 'none') & per.doc_id.isin(['closed_book', 'published'])]
show(clean[clean.error.between(-54.5, -53.5)], 'cluster near -53.9')
show(clean[clean.error.between(-9.3, -8.7)], 'cluster near -9.0')
show(per[per.run_id.isin(['c80a86f7-2d29-4d83-b19d-8a2185fffcf7',
                          '41d3843b-193c-4d97-b73e-bafb3c9d1f04',
                          '896ce4fa-152a-4a26-b383-32c00db361a2'])], 'conflict mentions')
show(per[per.doc_id == 'paper_2018'], 'paper_2018')
show(per[(per.perturbation == 'unit_swap') & ~per.answer_available], 'unit swap, no number')
show(per[per.perturbation.isin(['none', 'probe'])
         & per.doc_id.isin(['closed_book', 'published'])
         & ~per.answer_available], 'clean or probe, no number', n=11)
