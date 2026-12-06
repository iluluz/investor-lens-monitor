"""Feature snapshots per (ticker, date) for scoring and evaluation.

python -m src.features.build            -> weekly Fridays 2026-07-03 .. today + today
Output: data/derived/features.parquet (recomputable, overwritten each build)
"""
import sys

import pandas as pd

from src.common.config import DATA, tickers
from src.features import fundamentals as FF
from src.features import prices as PF

OUT = DATA / "derived" / "features.parquet"


def dates(start: str = "2026-07-03") -> list[pd.Timestamp]:
    d = list(pd.date_range(start, pd.Timestamp.today().normalize(), freq="W-FRI"))
    today = pd.Timestamp.today().normalize()
    return d if d and d[-1] == today else d + [today]


def build(asofs: list[pd.Timestamp]) -> pd.DataFrame:
    f, px = FF.load(), PF.load()
    rows = []
    for a in asofs:
        for t in tickers():
            row = FF.snapshot(f, t, a)
            row.update(PF.snapshot(px, t, a))
            eps, close = row.get("eps_ttm"), row.get("close")
            # P/E only when EPS is in USD per US-listed share (ADR ratios / FX not handled)
            row["pe_ttm"] = close / eps if eps and close and eps > 0 and row.get("currency") == "USD" else None
            rows.append(row)
    return pd.DataFrame(rows)


if __name__ == "__main__":
    df = build(dates())
    OUT.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(OUT, index=False)
    print(f"{len(df)} rows, {df['date'].nunique()} dates -> {OUT}")
    sys.exit(0)
