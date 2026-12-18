"""Descriptive tail checks for fixed outputs. No model selection or refitting."""
from pathlib import Path
import csv
import json
import numpy as np
import pyarrow.parquet as pq

def tabulate():
    root = Path("data/final")
    assert json.loads((root / "verification.json").read_bytes())["all_daily_losses_reproduced"]
    for h in (1, 3, 7, 14, 30):
        table = pq.read_table(root / f"test_{h}d.parquet", columns=["price","lower80","upper80","actual","GBM"])
        p, lo, hi, y, gbm = (col.to_numpy() for col in table.columns)
        valid = np.isfinite(y)
        width = p[valid] * (np.exp(hi[valid]) - np.exp(lo[valid]))
        median, q95, q99 = np.quantile(width, [.5,.95,.99])
        yield dict(horizon=h, count=len(width), median=median, p95=q95, p99=q99,
                   maximum=width.max(), over_10000=(width>10000).sum(),
                   max_gbm_error=np.abs(p[valid]*np.exp(gbm[valid])-y[valid]).max())

if __name__ == "__main__":
    rows=list(tabulate())
    dest=Path("output/interval_tails.csv")
    dest.parent.mkdir(exist_ok=True)
    with dest.open("w", newline="") as file:
        writer=csv.DictWriter(file,fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    print(dest.read_text())
