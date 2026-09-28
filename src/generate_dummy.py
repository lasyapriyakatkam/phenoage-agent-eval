import random
from pathlib import Path

import pandas as pd


random.seed(42)

records = []

for i in range(20):
    record = {
        "seqn": 100001 + i,
        "age": round(random.uniform(20, 79), 1),
        "albumin": round(random.uniform(35, 50), 1),
        "creatinine": round(random.uniform(50, 110), 1),
        "glucose": round(random.uniform(4.0, 7.0), 2),
        "crp": round(random.uniform(0.01, 1.0), 3),
        "lymph_pct": round(random.uniform(20, 45), 1),
        "mcv": round(random.uniform(80, 100), 1),
        "rdw": round(random.uniform(11.5, 15.0), 1),
        "alp": round(random.uniform(40, 130), 1),
        "wbc": round(random.uniform(4, 11), 1),
        "phenoage": None,
    }

    records.append(record)


df = pd.DataFrame(records)

project_root = Path(__file__).resolve().parent.parent
output_path = project_root / "data" / "dummy_20.csv"

df.to_csv(output_path, index=False)

print(f"Created {len(df)} dummy records.")
print(f"Saved to: {output_path}")
print()
print(df.head())