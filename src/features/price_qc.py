"""Price sanity checks before prices feed the agents.

python -m src.features.price_qc
1. OHLC consistency (low <= open/close <= high, volume > 0).
2. Big daily moves (|return| > 20%): "sector" if the sector median moved > 5% the same way that
   day (market event), else "isolated" -> check the print against a second source.
3. Cross-source: when the PM group's data/market/prices.parquet exists, compare its closes with
   the temporary yfinance file; differences above 1% are listed.
Exit code 1 if any isolated jump, OHLC error or cross-source mismatch is found.
"""
import sys

import numpy as np
import pandas as pd

from src.common.config import MARKET, RAW, universe

TMP = RAW / "prices_tmp.parquet"


def _load(path) -> pd.DataFrame:
    p = pd.read_parquet(path)
    p["date"] = pd.to_datetime(p["date"])
    return p.sort_values(["ticker", "date"])


def check(p: pd.DataFrame, jump: float = 0.20) -> dict:
    bad_ohlc = p[(p["low"] > p[["open", "close"]].min(axis=1) + 1e-6)
                 | (p["high"] < p[["open", "close"]].max(axis=1) - 1e-6) | (p["volume"] <= 0)]
    col = "adj_close" if "adj_close" in p else "close"
    p = p.assign(ret=p.groupby("ticker")[col].transform(lambda s: np.log(s).diff()))
    p = p.merge(universe()[["ticker", "sector"]], on="ticker")
    p["sector_med"] = p.groupby(["sector", "date"])["ret"].transform("median")
    j = p[p["ret"].abs() > jump].copy()
    same_way = np.sign(j["sector_med"]) == np.sign(j["ret"])
    j["kind"] = np.where(same_way & (j["sector_med"].abs() > 0.05), "sector", "isolated")
    return {"ohlc_errors": bad_ohlc[["ticker", "date"]], "jumps": j[["ticker", "date", "ret", "sector_med", "kind"]]}


def cross_source(tol: float = 0.01) -> pd.DataFrame | None:
    pm = MARKET / "prices.parquet"
    if not pm.exists() or not TMP.exists():
        return None
    a, b = _load(pm), _load(TMP)
    m = a.merge(b, on=["ticker", "date"], suffixes=("_pm", "_tmp"))
    m["diff"] = (m["close_pm"] / m["close_tmp"] - 1).abs()
    return m.loc[m["diff"] > tol, ["ticker", "date", "close_pm", "close_tmp", "diff"]]


if __name__ == "__main__":
    src = MARKET / "prices.parquet" if (MARKET / "prices.parquet").exists() else TMP
    r = check(_load(src))
    iso = r["jumps"][r["jumps"]["kind"] == "isolated"]
    print(f"source: {src.name}\nOHLC errors: {len(r['ohlc_errors'])}")
    print(f"jumps >20%: {len(r['jumps'])} ({len(iso)} isolated)\n{r['jumps'].tail(15).to_string(index=False)}")
    xs = cross_source()
    print("cross-source: PM prices not landed yet" if xs is None else f"cross-source mismatches >1%: {len(xs)}")
    sys.exit(1 if len(iso) or len(r["ohlc_errors"]) or (xs is not None and len(xs)) else 0)
