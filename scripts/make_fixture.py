"""Write MOCK scores + ranking so the report and app can be built before the real agent lands.

Output (local only, keep data/mock/ in .gitignore):
    data/mock/scores.parquet   Signal schema rows (ticker, date, investor, score, ...)
    data/mock/ranking.parquet  Ninon's ranking columns (+ n_investors, model)

Usage (from the repo root):
    python scripts/make_fixture.py            # last 60 trading days
    python scripts/make_fixture.py --days 120

The ranking uses compute_ranking() in src/report/tables.py (the agreed rule).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.report.tables import INVESTORS, MARKET_DIR, SCORE_PATHS, compute_ranking, load_universe  # noqa: E402

# Rough lens tilts by sector so the mock looks plausible (not a real view).
SECTOR_TILT = {
    "buffett": {"finance": 30, "chips": -10, "nuclear": 0},
    "munger": {"finance": 20, "chips": 0, "nuclear": -15},
    "duan": {"finance": -5, "chips": 25, "nuclear": -10},
}
FACTORS = {
    "buffett": ["durable moat", "owner earnings", "pricing power", "balance sheet strength"],
    "munger": ["quality of management", "simplicity of the business", "incentives", "avoiding obvious mistakes"],
    "duan": ["business model", "company culture", "long-term value", "the 'stop doing' list"],
}


def trading_dates(days: int) -> list[str]:
    prices = MARKET_DIR / "prices.parquet"
    if prices.exists():
        try:
            d = pd.read_parquet(prices, columns=["date"])["date"]
            d = pd.to_datetime(d).dt.strftime("%Y-%m-%d").drop_duplicates().sort_values()
            if len(d):
                return d.tail(days).tolist()
        except Exception as exc:  # noqa: BLE001
            print(f"could not read prices dates ({exc}); using business days")
    end = pd.Timestamp.today().normalize()
    return pd.bdate_range(end=end, periods=days).strftime("%Y-%m-%d").tolist()


def build_scores(universe: pd.DataFrame, dates: list[str], seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for inv in INVESTORS:
        for _, u in universe.iterrows():
            sector = str(u["sector"]).lower()
            tilt = next((v for k, v in SECTOR_TILT[inv].items() if k in sector), 0)
            level = tilt + rng.normal(0, 25)
            for d in dates:
                level = 0.9 * level + 0.1 * tilt + rng.normal(0, 6)  # slow drift, mean-reverting
                score = int(np.clip(round(level), -100, 100))
                factor = FACTORS[inv][rng.integers(len(FACTORS[inv]))]
                stance = "bullish" if score > 15 else ("bearish" if score < -15 else "neutral")
                rows.append({  # same columns as the scores table in src/common/schema.py (main)
                    "ticker": u["ticker"],
                    "date": d,
                    "investor": inv,
                    "stance": stance,
                    "score": score,
                    "confidence": round(abs(score) / 100, 2),
                    "reasoning": (
                        f"MOCK: {inv.title()} lens rates {u['ticker']} {score:+d} mainly on {factor}. "
                        "Placeholder text until the real agent lands."
                    ),
                    "key_points": json.dumps([f"mock strength: {factor}"]),
                    "risks": json.dumps(["mock risk: valuation"]),
                    "cited_chunk_ids": json.dumps([f"{inv[0].upper()}-00{int(rng.integers(1, 7))}"]),
                    "cited_data_fields": json.dumps(["roe_ttm", "ret_12m"]),
                    "model": "mock",
                    "mode": "live",
                    "kb_version": "mock",
                    "abstained": False,
                    "prompt_key": "mock",
                    "source": "mock",
                    "as_of": d,
                    "ingested_at": f"{d}T22:00:00Z",
                })
    return pd.DataFrame(rows)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=60)
    args = ap.parse_args()

    universe = load_universe()
    dates = trading_dates(args.days)
    scores = build_scores(universe, dates)
    ranking = compute_ranking(scores, universe)
    ranking["model"] = "mock"

    out = SCORE_PATHS["mock"]
    out["scores"].parent.mkdir(parents=True, exist_ok=True)
    scores.to_parquet(out["scores"], index=False)
    ranking.to_parquet(out["ranking"], index=False)
    print(f"wrote {len(scores)} score rows and {len(ranking)} ranking rows "
          f"({len(universe)} tickers x {len(dates)} days, {dates[0]} to {dates[-1]}) to {out['scores'].parent}")


if __name__ == "__main__":
    main()
