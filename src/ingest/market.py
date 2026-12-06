"""PM group market data: daily prices (Tiingo) and company news (Finnhub).

Usage (from the repo root):
    python -m src.ingest.market --backfill          # 2 years of prices + 1 year of news
    python -m src.ingest.market                     # daily run: re-pull the last 5 days
    python -m src.ingest.market prices --backfill   # only one job: prices or news
    python -m src.ingest.market news --days 200     # news for a chosen number of days

Finnhub returns at most ~250 articles per request, so a week that hits the cap is
re-fetched one day at a time. News is saved ticker by ticker, so stopping early keeps
everything fetched so far.

Re-running is always safe: store.append keeps the first row for each key.
Keys are sent in HTTP headers (never in URLs), so they cannot leak into logs.
News: only headline, summary, url and publisher are stored, never full text.
"""
import argparse
import sys
from datetime import date, timedelta

import pandas as pd

from src.common.config import env, tickers
from src.common.http import Http
from src.common.store import append, log_run

UA = "investor-lens-monitor (MIT course project)"
TIINGO = "https://api.tiingo.com/tiingo/daily/{ticker}/prices"
FINNHUB = "https://finnhub.io/api/v1/company-news"
FINNHUB_SYMBOL = {"BRK-B": "BRK.B"}  # Finnhub spells some tickers differently


def _scrub(text: str) -> str:
    """Remove API keys from any message before it is printed or logged."""
    for name in ("TIINGO_API_KEY", "FINNHUB_API_KEY"):
        k = env(name)
        if k:
            text = text.replace(k, "***")
    return text


def prices(days_back: int = 5) -> dict:
    key = env("TIINGO_API_KEY")
    if not key:
        return {"skipped": "TIINGO_API_KEY not set"}
    http = Http(UA, max_per_sec=1)
    start = (date.today() - timedelta(days=days_back)).isoformat()
    frames, errors = [], []
    for t in tickers():
        try:
            rows = http.get(TIINGO.format(ticker=t), params={"startDate": start, "format": "json"},
                            headers={"Authorization": f"Token {key}"}).json()
        except Exception as e:  # noqa: BLE001  one ticker failing never stops the others
            errors.append(_scrub(f"{t}: {e}"))
            print(f"  {t}: FAILED")
            continue
        print(f"  {t}: {len(rows)} days")
        if not rows:
            continue
        df = pd.DataFrame(rows)
        frames.append(pd.DataFrame({
            "ticker": t,
            "date": pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d"),
            "open": df["open"].astype(float),
            "high": df["high"].astype(float),
            "low": df["low"].astype(float),
            "close": df["close"].astype(float),
            "adj_close": df["adjClose"].astype(float),
            "volume": df["volume"].astype("int64"),
        }))
    if not frames:
        return {"new_rows": 0, "errors": errors or ["no rows returned"]}
    out = pd.concat(frames, ignore_index=True)
    out["source"] = "tiingo"
    out["as_of"] = out["date"]  # a daily bar is public at that day's close
    r = append("prices", out)
    r["errors"] = errors
    return r


CAP = 240  # Finnhub returns at most ~250 items per request


def news(days_back: int = 5, chunk_days: int = 7) -> dict:
    key = env("FINNHUB_API_KEY")
    if not key:
        return {"skipped": "FINNHUB_API_KEY not set"}
    http = Http(UA, max_per_sec=0.9)  # free tier: 60 calls per minute
    end = date.today()
    start = end - timedelta(days=days_back)

    def get(t, d1, d2):
        return http.get(FINNHUB, params={"symbol": FINNHUB_SYMBOL.get(t, t),
                                         "from": d1.isoformat(), "to": d2.isoformat()},
                        headers={"X-Finnhub-Token": key}).json() or []

    new_rows, errors = 0, []
    for t in tickers():
        rows, d, split = [], start, 0
        try:
            while d <= end:
                d2 = min(d + timedelta(days=chunk_days - 1), end)
                chunk = get(t, d, d2)
                if len(chunk) >= CAP and d2 > d:  # capped: fetch day by day instead
                    split += 1
                    chunk = []
                    for i in range((d2 - d).days + 1):
                        day = d + timedelta(days=i)
                        chunk.extend(get(t, day, day))
                rows.extend(chunk)
                d = d2 + timedelta(days=1)
        except Exception as e:  # noqa: BLE001  keep what we have for this ticker
            errors.append(_scrub(f"{t}: {e}"))
            print(f"  {t}: FAILED part-way, saving the {len(rows)} articles fetched")
        if rows:
            df = pd.DataFrame(rows)
            ts = pd.to_datetime(df["datetime"], unit="s", utc=True)
            out = pd.DataFrame({
                "news_id": df["id"].astype(str),
                "ticker": t,
                "date": ts.dt.tz_convert("America/New_York").dt.strftime("%Y-%m-%d"),
                "published_at": ts.dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "headline": df["headline"].astype(str),
                "summary": df["summary"].astype(str),
                "url": df["url"].astype(str),
                "publisher": df["source"].astype(str),
            }).drop_duplicates(["news_id", "ticker"])
            out["source"] = "finnhub"
            out["as_of"] = out["published_at"]
            r = append("news", out)  # save after each ticker
            new_rows += r["new_rows"]
            extra = f", {split} busy weeks fetched day by day" if split else ""
            print(f"  {t}: {len(out)} articles, {r['new_rows']} new{extra}")
        else:
            print(f"  {t}: 0 articles")
    return {"table": "news", "new_rows": new_rows, "errors": errors}


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("jobs", nargs="*", help="prices and/or news (default: both)")
    ap.add_argument("--backfill", action="store_true", help="prices 2 years, news 1 year")
    ap.add_argument("--days", type=int, default=None, help="how many days back to pull")
    a = ap.parse_args(argv)
    chosen = a.jobs or ["prices", "news"]
    bad = [j for j in chosen if j not in ("prices", "news")]
    if bad:
        ap.error(f"unknown job {bad}: use prices and/or news")
    days = {"prices": a.days or (730 if a.backfill else 5),
            "news": a.days or (365 if a.backfill else 5)}
    jobs = {"prices": lambda: prices(days["prices"]), "news": lambda: news(days["news"])}
    failed = 0
    for name in chosen:
        print(f"== {name} (last {days[name]} days)")
        try:
            r = jobs[name]()
            status = "skipped" if "skipped" in r else ("partial" if r.get("errors") else "ok")
        except Exception as e:  # noqa: BLE001
            r, status = {"error": _scrub(f"{type(e).__name__}: {e}")}, "fail"
            failed += 1
        log_run(name, status, _scrub(str(r)), r.get("new_rows", 0))
        print(f"[{status}] {name}: {r}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
