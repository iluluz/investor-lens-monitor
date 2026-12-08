"""Choose the tier thresholds and the change buffer from stored results (no model calls, free).

python -m src.eval.tier_calibration

1. Thresholds: on the sampled backtest (5 dates x 24, Claude scores), for each "fit" threshold:
   companies per date in the fit tier, and their mean 4-week excess return (all 24 / within sector)
   next to the rest. Same for the "watch" threshold vs the "no" tier.
2. Buffer: a simulated daily run over 20 weeks. Each company's score is its sampled-backtest score
   (changing every 4 weeks, as observed), plus run-to-run noise drawn from the noise test
   (5 companies x 3 identical runs). Counts tier changes per week, all 24 x 3 lenses together,
   for one run per day and for the mean of 3 runs, at each buffer.
"""
import json

import numpy as np
import pandas as pd

from src.agents import lens as L
from src.agents import tiers as T
from src.eval import evaluate as E
from src.eval.sample_backtest import DATES

NOISE = L.OUT.parent / "noise_2026-12-04.parquet"


def scores() -> pd.DataFrame:
    s = pd.read_parquet(L.OUT)
    s = s[s["date"].isin(DATES) & s["kb_version"].str.startswith("kb-") & ~s["abstained"].astype(bool)]
    return s.drop_duplicates(["ticker", "date"], keep="last")


def long(s: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for r in s.itertuples():
        for i in T.INVESTORS:
            blocked = getattr(r, f"{i}_score") is None or pd.isna(getattr(r, f"{i}_score"))
            rows.append({"ticker": r.ticker, "date": r.date, "investor": i, "score": getattr(r, f"{i}_score"),
                         "valuation": r.valuation_score, "blocked": blocked,
                         "vetoes": json.loads(getattr(r, f"{i}_vetoes") or "[]")})
    return pd.DataFrame(rows)


def thresholds(lg: pd.DataFrame, fwd: pd.DataFrame) -> None:
    d = lg.merge(fwd[fwd["h"] == 4][["ticker", "date", "excess", "excess_sector"]], on=["ticker", "date"])
    no_margin = (d["investor"] == "buffett") & (d["valuation"] <= 2)
    out = []
    for fit in (3.5, 3.6, 3.7, 3.75, 3.8, 3.9, 4.0):
        is_fit = (d["score"] >= fit) & ~no_margin & ~d["blocked"]
        for i in T.INVESTORS:
            m = d["investor"] == i
            a, b = d[m & is_fit], d[m & ~is_fit]
            out.append({"fit >=": fit, "investor": i, "per date": len(a) / len(DATES),
                        "fit excess": a["excess"].mean(), "rest excess": b["excess"].mean(),
                        "fit excess (sector)": a["excess_sector"].mean(), "rest excess (sector)": b["excess_sector"].mean()})
    print("fit threshold: companies per date in 'fit', mean 4-week excess return of fit vs the rest")
    print(pd.DataFrame(out).round(3).to_string(index=False))
    out = []
    for watch in (2.75, 3.0, 3.25):
        is_no = (d["score"] < watch) | d["blocked"]
        for i in T.INVESTORS:
            m = d["investor"] == i
            a, b = d[m & is_no], d[m & ~is_no]
            out.append({"watch >=": watch, "investor": i, "no per date": len(a) / len(DATES),
                        "no excess": a["excess"].mean(), "rest excess": b["excess"].mean(),
                        "no excess (sector)": a["excess_sector"].mean(), "rest excess (sector)": b["excess_sector"].mean()})
    print("\nwatch threshold: companies per date in 'no', mean 4-week excess return of 'no' vs the rest")
    print(pd.DataFrame(out).round(3).to_string(index=False))


def noise_draws() -> np.ndarray:
    n = pd.read_parquet(NOISE)
    dev = []
    for i in T.INVESTORS:
        g = n.groupby("ticker")[f"{i}_score"]
        dev.append((n[f"{i}_score"] - g.transform("mean")).dropna().to_numpy())
    dev = np.concatenate(dev)
    return dev * np.sqrt(3 / 2)  # deviations from a 3-run mean understate one run's spread


def simulate(lg: pd.DataFrame, dev: np.ndarray, runs: int, buffer: float, sims: int = 40, seed: int = 0, days_per_date: int = 20) -> float:
    """Mean tier changes per week (all companies and lenses together) over 20 simulated weeks."""
    rng = np.random.default_rng(seed)
    weeks = 20  # days_per_date runs per 4-week block: 20 = daily, 4 = weekly
    lg = lg.sort_values(["ticker", "investor", "date"])
    paths = []  # one row per (company, lens): the day-by-day score, valuation, blocked flag
    for _, g in lg.groupby(["ticker", "investor"]):
        paths.append((g["investor"].iloc[0], np.repeat(g["score"].to_numpy(float), days_per_date),
                      np.repeat(g["valuation"].to_numpy(float), days_per_date), np.repeat(g["blocked"].to_numpy(), days_per_date)))
    old = T.BUFFER
    T.BUFFER = buffer
    try:
        total = 0
        for _ in range(sims):
            for inv, sc, val, blk in paths:
                noisy = sc + rng.choice(dev, (len(sc), runs)).mean(axis=1)
                prev = None
                for k in range(len(sc)):
                    t = "no" if blk[k] else T.tier(float(noisy[k]), inv, float(val[k]), prev)
                    total += prev is not None and t != prev
                    prev = t
        return total / sims / weeks
    finally:
        T.BUFFER = old


def main() -> None:
    s = scores()
    lg = long(s)
    fwd = E.forward_returns(DATES, (4,))
    pd.set_option("display.width", 200)
    thresholds(lg, fwd)
    dev = noise_draws()
    print(f"\nnoise: one run's lens score differs from the average by sd {dev.std():.3f} "
          f"(max {np.abs(dev).max():.2f}); mean of 3 runs: sd {dev.std() / np.sqrt(3):.3f}")
    rows = []
    for b in (0.0, 0.05, 0.1, 0.15, 0.2, 0.25, 0.3):
        rows.append({"buffer": b, "1 run/day": simulate(lg, dev, 1, b), "mean of 3/day": simulate(lg, dev, 3, b),
                     "no noise (real changes only)": simulate(lg, np.zeros(1), 1, b, sims=1)})
    print("\ntier changes per week, 24 companies x 3 lenses together (simulated daily runs)")
    print(pd.DataFrame(rows).round(2).to_string(index=False))


if __name__ == "__main__":
    main()
