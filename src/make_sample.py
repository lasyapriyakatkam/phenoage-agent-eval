"""Pick the fixed evaluation sample.

Reads  data/ground_truth.csv
Writes data/eval_sample.csv   (the paired sample used in every condition)
       data/extreme_cases.csv (high-PhenoAge records, documented add-on)

Every condition draws from the same records so comparisons are paired:
differences between conditions are not confounded by which people were
sampled.

The extreme records are written separately rather than forced into the
sample. A random draw of this size will usually contain none of them, and
padding the sample with them would bias every rate we report. Keeping
them as a named add-on set means they can be run deliberately and
reported separately.

Run:  python make_sample.py
"""

import sys
from pathlib import Path

import pandas as pd

RANDOM_SEED = 20260925
SAMPLE_N = 100
EXTREME_THRESHOLD = 120   # years

ROOT = Path(__file__).resolve().parent.parent
IN_PATH = ROOT / "data" / "ground_truth.csv"
SAMPLE_PATH = ROOT / "data" / "eval_sample.csv"
EXTREME_PATH = ROOT / "data" / "extreme_cases.csv"


def main():
    if not IN_PATH.exists():
        sys.exit(f"{IN_PATH} not found - run build_ground_truth.py first")

    truth = pd.read_csv(IN_PATH)
    print(f"{len(truth):,} records in")

    sample = truth.sample(n=SAMPLE_N, random_state=RANDOM_SEED)
    sample = sample.sort_values("seqn").reset_index(drop=True)
    sample.to_csv(SAMPLE_PATH, index=False)

    extreme = truth[truth["phenoage"] > EXTREME_THRESHOLD]
    extreme = extreme.sort_values("phenoage", ascending=False).reset_index(drop=True)
    extreme.to_csv(EXTREME_PATH, index=False)

    overlap = set(sample["seqn"]) & set(extreme["seqn"])

    print(f"\neval_sample.csv   {len(sample):>4} records")
    print(f"  age       {sample['age'].min():.0f}-{sample['age'].max():.0f}"
          f"  (mean {sample['age'].mean():.1f})")
    print(f"  phenoage  {sample['phenoage'].min():.1f}-{sample['phenoage'].max():.1f}"
          f"  (mean {sample['phenoage'].mean():.1f})")

    print(f"\nextreme_cases.csv {len(extreme):>4} records  "
          f"(phenoage > {EXTREME_THRESHOLD})")
    if len(extreme):
        print(f"  phenoage  {extreme['phenoage'].min():.1f}-"
              f"{extreme['phenoage'].max():.1f}")
    print(f"  overlap with eval_sample: {len(overlap)}")

    print(f"\nrepresentativeness: full set mean phenoage "
          f"{truth['phenoage'].mean():.1f}, sample {sample['phenoage'].mean():.1f}")


if __name__ == "__main__":
    main()
