"""Daily run: update data -> features -> value_lens scores -> tiers -> scores table -> audit.

python -m src.run_daily                    full run for the latest price date (billed: ~$0.18, 24 companies x 3 runs)
python -m src.run_daily --skip-ingest      reuse the data already on disk
python -m src.run_daily --no-score         stop before the model calls (tiers / audit from stored scores)
python -m src.run_daily --date 2026-12-04  score a given date instead of the latest price date
python -m src.run_daily --ci               GitHub Actions (.github/workflows/daily_score.yml): the other
                                           workflows already pulled SEC data, prices and news, so only
                                           insider trades and profiles are updated; stops at once (no
                                           model calls) when the date is already scored

Retrieval follows Jack's route (src/agents/lens.py, cards_for): the closest principle card first
(index built from the card files in git, kb_pipeline/build_cards_index.py), plus the investor's
raw-text passage when no card is within 0.52 (search_raw, raw-text DB at KB_CHROMA_DIR). Locally
the raw-text DB is required. GitHub Actions never has it (KB_RAW_OPTIONAL=1): scoring goes on while
every card is within 0.52 and stops if any slot would need a raw passage.
A failing data job is logged and the run goes on with the data on disk; scoring only starts if
prices and features exist for the date.
Outputs: data/derived/value_lens/scores.parquet (all results), tiers.parquet (tier history),
data/market/scores.parquet (the product table, docs/scores_format_handover.md) and a printed summary of tier changes since the previous run.
"""
import argparse
import sys
import traceback
from datetime import date, timedelta

import pandas as pd

from src.common.config import DATA, universe

VL_DIR = DATA / "derived" / "value_lens"
TIERS = VL_DIR / "tiers.parquet"


def step(name, fn):
    print(f"\n== {name}", flush=True)
    try:
        r = fn()
        print(f"   ok: {r if not isinstance(r, pd.DataFrame) else f'{len(r)} rows'}")
        return r
    except Exception as e:  # noqa: BLE001  one failing step never stops the run
        print(f"   FAILED: {type(e).__name__}: {e}")
        traceback.print_exc(limit=1)
        return None


def ingest(scoring_only: bool = False):
    from src.ingest import insiders, market, run_all
    from src.features import profiles
    if not scoring_only:
        step("structured data (SEC, Treasury, FX, EIA, 13F)", lambda: run_all.main())
        step("prices and news (Tiingo, Finnhub)", lambda: market.main([]))
    step("insider trades (Form 4, incremental)", lambda: insiders.fetch((date.today() - timedelta(days=400)).isoformat()))

    def maybe_profiles():  # re-read annual filings only when a new one has arrived
        from src.common.store import read
        fl = read("filings")
        have = set(pd.read_parquet(profiles.OUT)["accession"]) if profiles.OUT.exists() else set()
        latest = fl[fl["form"].isin(profiles.ANNUAL)].sort_values("date").groupby("ticker").tail(1)
        return profiles.fetch() if not set(latest["accession"]) <= have else "no new annual filing"
    step("company profiles (revenue mix)", maybe_profiles)


def already_scored(d: str) -> bool:
    """Every ticker already has a 3-run result for d in the product table (a second run of the day pays nothing)."""
    from src.agents import export_scores
    from src.agents import lens as L
    if not export_scores.OUT.exists():
        return False
    s = pd.read_parquet(export_scores.OUT)
    s = s[(s["date"] == d) & (s["runs"] >= L.RUNS)]
    return set(universe()["ticker"]) <= set(s["ticker"])


def latest_price_date() -> str:
    from src.features import prices as PF
    px = PF.load()
    return px.groupby("ticker")["date"].max().min().date().isoformat()  # a date every ticker has


def features(d: str):
    from src.features import build as B
    f = B.build([pd.Timestamp(d)])
    old = pd.read_parquet(B.OUT) if B.OUT.exists() else pd.DataFrame()
    if len(old):
        old = old[old["date"] != d]
    out = pd.concat([old, f], ignore_index=True)
    out.to_parquet(B.OUT, index=False)
    return f


def score(d: str):
    from src.agents import lens as L
    rows = L.score_many(list(universe()["ticker"]), d, L.context(d))  # L.RUNS runs each, averaged
    for r in rows:
        print(f"   {r['ticker']:6} " + ("ABSTAIN " + r.get("checks", "") if r["abstained"] else
              f"B {r['buffett_score']} M {r['munger_score']} D {r['duan_score']} (runs {r['runs']})"), flush=True)
    return f"{L.save(rows)} saved, {sum(r['abstained'] for r in rows)} abstained"


def tiers(d: str) -> pd.DataFrame:
    """Tier history is rebuilt from all stored scores up to d, so the buffer always sees the date before."""
    from src.agents import lens as L
    from src.agents import tiers as T
    s = pd.read_parquet(L.OUT)
    s = s[(s["date"] <= d) & s["kb_version"].str.startswith("kb-") & ~s["abstained"].astype(bool)]
    hist = T.history(s.drop_duplicates(["ticker", "date"], keep="last"))
    VL_DIR.mkdir(parents=True, exist_ok=True)
    hist.to_parquet(TIERS, index=False)
    t = hist[hist["date"] == d]
    for i in T.INVESTORS:
        g = t[t["investor"] == i]
        print(f"   {i:8} " + " | ".join(f"{T.LABEL[k]}: {', '.join(sorted(g.loc[g['tier'] == k, 'ticker']))}"
                                         for k in ("fit", "watch", "no")))
    ch = t[t["changed"]]
    print("   tier changes since last run: " + ("none" if ch.empty else
          "; ".join(f"{r.ticker} {r.investor} {r.prev_tier} -> {r.tier} ({r.score})" for r in ch.itertuples())))
    return t


def export():
    from src.agents import export_scores
    return export_scores.main()


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date")
    ap.add_argument("--skip-ingest", action="store_true")
    ap.add_argument("--no-score", action="store_true")
    ap.add_argument("--ci", action="store_true")
    a = ap.parse_args(argv)
    d = a.date or step("latest price date", latest_price_date)
    if not d:
        print("no price date: stop")
        return 1
    print(f"\nscoring date: {d}")
    if a.ci and already_scored(d):
        print(f"{d} is already scored ({len(universe())} companies, 3 runs): nothing to do")
        return 0
    if not a.skip_ingest:
        ingest(scoring_only=a.ci)
    if step("features", lambda: features(d)) is None:
        print("features failed: stop before scoring")
        return 1
    if not a.no_score:
        step("value_lens scores (Claude, billed)", lambda: score(d))
    step("tiers", lambda: tiers(d))
    step("export scores table (data/market/scores.parquet)", export)
    from src.eval import audit_lens
    step("audit (numbers, quotes, card ids, Treasury rule)", lambda: audit_lens.main(d))
    if a.ci and not a.no_score and not already_scored(d):
        print(f"not every company has a {d} result: the workflow fails so someone looks (results so far are kept)")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
