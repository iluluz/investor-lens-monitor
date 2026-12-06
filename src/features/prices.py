"""Price features (momentum, volatility, drawdown) read from the PM group's `prices` table.

Stop-loss: until data/market/prices.parquet exists, a LOCAL yfinance pull is used
(data/raw/prices_tmp.parquet, gitignored, same schema). Delete it once PM data lands.
"""
import numpy as np
import pandas as pd

from src.common.config import MARKET, RAW, tickers

TMP = RAW / "prices_tmp.parquet"


def fetch_tmp(start: str = "2024-06-01") -> pd.DataFrame:
    import yfinance as yf
    df = yf.download(tickers(), start=start, auto_adjust=False, progress=False, group_by="ticker", threads=False)
    rows = []
    for t in tickers():
        if t not in df.columns.get_level_values(0):
            continue
        d = df[t].dropna(subset=["Close"]).reset_index()
        rows.append(pd.DataFrame({"ticker": t, "date": d["Date"].dt.strftime("%Y-%m-%d"), "open": d["Open"],
                                  "high": d["High"], "low": d["Low"], "close": d["Close"],
                                  "adj_close": d["Adj Close"], "volume": d["Volume"], "source": "yfinance_tmp"}))
    out = pd.concat(rows, ignore_index=True)
    out["as_of"] = out["date"]
    out.to_parquet(TMP, index=False)
    return out


def load() -> pd.DataFrame:
    p = MARKET / "prices.parquet"
    df = pd.read_parquet(p) if p.exists() else (pd.read_parquet(TMP) if TMP.exists() else fetch_tmp())
    df["date"] = pd.to_datetime(df["date"])
    return df.sort_values(["ticker", "date"])


def snapshot(px: pd.DataFrame, ticker: str, asof: pd.Timestamp) -> dict:
    s = px[(px["ticker"] == ticker) & (px["date"] <= asof)].set_index("date")["adj_close"].dropna()
    if len(s) < 30:
        return {}
    r = np.log(s).diff().dropna()

    def ret(n, skip=0):
        return float(s.iloc[-1 - skip] / s.iloc[-1 - n] - 1) if len(s) > n else None

    hi = s.iloc[-252:].max()
    return {
        "price_date": s.index[-1].date().isoformat(), "close_adj": float(s.iloc[-1]),
        "close": float(px[(px["ticker"] == ticker) & (px["date"] == s.index[-1])]["close"].iloc[0]),
        "ret_1m": ret(21), "ret_3m": ret(63), "ret_6m": ret(126), "ret_12_1m": ret(252, 21),
        "vol_20d": float(r.iloc[-20:].std() * np.sqrt(252)), "vol_60d": float(r.iloc[-60:].std() * np.sqrt(252)),
        "drawdown_52w": float(s.iloc[-1] / hi - 1),
    }
