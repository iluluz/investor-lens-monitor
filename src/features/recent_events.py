"""Recent major events for the value_lens prompt: 8-K filings (last 90 days) and news headlines that
name the company (last 30 days), both cut at the scoring date (point-in-time).

python -m src.features.recent_events NVDA 2026-12-04

Finnhub tags many articles with a ticker the article is not about, so a headline is kept only when it
names the company (word match on the aliases below). Headlines about share-price moves, ratings, price
targets or stock picks are dropped (CHATTER), and so are duplicates; the newest MAX_NEWS are shown. Headlines are press, not verified facts: the prompt says so.
"""
import re
import sys

import pandas as pd

from src.common.store import read

NEWS_DAYS, FILING_DAYS, MAX_NEWS, MAX_FILINGS = 30, 90, 10, 8
ALIASES = {
    "CCJ": ["Cameco"], "LEU": ["Centrus"], "CEG": ["Constellation Energy"], "VST": ["Vistra"],
    "NEE": ["NextEra"], "OKLO": ["Oklo"], "GEV": ["GE Vernova"], "FSLR": ["First Solar"],
    "NVDA": ["Nvidia", "NVIDIA"], "AMD": ["AMD", "Advanced Micro"], "AVGO": ["Broadcom"], "CRDO": ["Credo"],
    "TSM": ["TSMC", "Taiwan Semiconductor"], "INTC": ["Intel"], "ASML": ["ASML"], "MU": ["Micron"],
    "JPM": ["JPMorgan", "JP Morgan", "JPMorgan Chase"], "BAC": ["Bank of America", "BofA"], "GS": ["Goldman"],
    "V": ["Visa"], "AXP": ["American Express", "Amex"], "MCO": ["Moody's", "Moody’s"], "BRK-B": ["Berkshire"],
    "CB": ["Chubb"],
}
ITEMS_8K = {  # Form 8-K item -> plain words
    "1.01": "entered a material agreement", "1.02": "ended a material agreement", "1.03": "bankruptcy or receivership",
    "1.05": "cybersecurity incident", "2.01": "completed an acquisition or disposal", "2.02": "results of operations",
    "2.03": "new direct financial obligation (debt)", "2.04": "debt acceleration trigger", "2.05": "exit or restructuring costs",
    "2.06": "material impairment", "3.01": "delisting notice", "3.02": "unregistered sale of shares",
    "3.03": "change to shareholder rights", "4.01": "change of auditor", "4.02": "past financial statements no longer reliable",
    "5.01": "change in control", "5.02": "officer / director change or executive pay arrangement",
    "5.03": "bylaw or fiscal year change", "5.07": "shareholder vote results", "7.01": "Regulation FD disclosure",
    "8.01": "other events",
}


def _pattern(t: str) -> re.Pattern:
    return re.compile(r"(?<![A-Za-z])(?:" + "|".join(re.escape(a) for a in ALIASES[t]) + r")(?![A-Za-z])")


# market chatter, not news about the business: share-price moves, ratings and price targets, stock picks
_W = r"(?<![A-Za-z])(?:{})(?![A-Za-z])"
CHATTER = re.compile(_W.format("|".join([
    "stocks?", "shares?", "price targets?", "PT", "ratings?", "analysts?", "upgrades?", "downgrades?",
    "buy", "sell", "hold", "overweight", "underweight", "outperform", "upside", "undervalued", "overvalued",
    "ETFs?", "market cap", "valuation", "bull(?:ish)?", "bear(?:ish)?", "rally", "watch(?:ing)?", "radars?",
    "what.?s happening", "should you", "here.?s (?:how|why)"])), re.I)


def news_for(t: str, date: str, news: pd.DataFrame) -> pd.DataFrame:
    d = pd.Timestamp(date)
    n = news[(news["ticker"] == t)]
    n = n[(pd.to_datetime(n["date"]) <= d) & (pd.to_datetime(n["date"]) > d - pd.Timedelta(days=NEWS_DAYS))]
    h = n["headline"].fillna("")
    n = n[h.str.contains(_pattern(t)) & ~h.str.contains(CHATTER)]
    n = n.assign(_k=n["headline"].str.lower().str.replace(r"[^a-z0-9 ]", "", regex=True).str.strip())
    n = n.sort_values("published_at", ascending=False).drop_duplicates("_k")
    return n.head(MAX_NEWS)


def filings_for(t: str, date: str, fl: pd.DataFrame) -> pd.DataFrame:
    d = pd.Timestamp(date)
    f = fl[(fl["ticker"] == t) & (fl["form"].isin(["8-K", "6-K"]))]
    f = f[(pd.to_datetime(f["date"]) <= d) & (pd.to_datetime(f["date"]) > d - pd.Timedelta(days=FILING_DAYS))]
    return f.sort_values("date", ascending=False).head(MAX_FILINGS)


def render_events(t: str, date: str, news: pd.DataFrame, fl: pd.DataFrame) -> str:
    lines = [f"Recent major events (as of {date}; 8-K filings from the last {FILING_DAYS} days and news headlines "
             f"naming the company from the last {NEWS_DAYS} days). Headlines are press reports and opinion, "
             "not verified facts; use one only if it bears on the business itself, not on the share price:"]
    f = filings_for(t, date, fl)
    for r in f.itertuples():
        items = [i.strip() for i in str(r.items or "").split(",") if i.strip() and i.strip() != "9.01"]
        what = "; ".join(ITEMS_8K.get(i, f"item {i}") for i in items) or ("foreign issuer report" if r.form == "6-K" else "filing")
        lines.append(f"- {r.date} {r.form}: {what}")
    if f.empty:
        lines.append(f"- No 8-K filings in the last {FILING_DAYS} days.")
    n = news_for(t, date, news)
    for r in n.itertuples():
        lines.append(f"- {r.date} news ({r.publisher}): {str(r.headline).strip()}")
    if n.empty:
        lines.append(f"- No news headlines naming the company in the last {NEWS_DAYS} days.")
    return "\n".join(lines)


def load() -> tuple[pd.DataFrame, pd.DataFrame]:
    news = read("news")[["ticker", "date", "published_at", "headline", "publisher"]]
    return news, read("filings")


if __name__ == "__main__":
    news, fl = load()
    print(render_events(sys.argv[1], sys.argv[2], news, fl))
