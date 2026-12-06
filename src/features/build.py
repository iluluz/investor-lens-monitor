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
            usd = row.get("currency") == "USD"
            row["pe_ttm"] = close / eps if eps and close and eps > 0 and usd else None
            # valuation given ready-made, so the agent never has to derive it (smoke test: Duan
            # computed market value himself). Market value = price x (net income / EPS).
            ni = row.get("net_income_ttm")
            mcap = close * ni / eps if usd and eps and close and ni and eps > 0 and ni > 0 else None
            fcf, eq = row.get("fcf_ttm"), row.get("equity")
            row["market_cap_est"] = mcap
            row["fcf_yield"] = fcf / mcap if mcap and fcf is not None and fcf == fcf else None
            row["price_to_book"] = mcap / eq if mcap and eq and eq == eq and eq > 0 else None
            rows.append(row)
    return pd.DataFrame(rows)


if __name__ == "__main__":
    df = build(dates())
    OUT.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(OUT, index=False)
    print(f"{len(df)} rows, {df['date'].nunique()} dates -> {OUT}")
    sys.exit(0)
