"""Write MOCK value_lens scores so the report and app can be tested without real scores.

Same format as the real table (docs/scores_format_handover.md): per ticker x date x investor a
1.0-5.0 lens score, a tier (fit / watch / no) with prev_tier and tier_changed, vetoes, the six
subscores, subscore_detail, missing_inputs, runs and score_spread. Every text says MOCK.

Output (local only, data/mock/ is gitignored):
    data/mock/scores.parquet

Usage (from the repo root):
    python scripts/make_fixture.py                         # 5 four-weekly 'backtest' dates + the last 20 trading days 'live'
    python scripts/make_fixture.py --days 10 --backtest 0  # only the last 10 trading days

How the mock is built (so it behaves like the real thing):
- six subscores per company from a sector profile, drifting slowly; each is the mean of 3 runs;
- lens score = the weighted mean of docs/value_lens.md section 4;
- vetoes: Buffett valuation <= 2 (no margin of safety, score kept) and management <= 1 (blocking);
  Munger understandability <= 2 (blocking); Duan understandability <= 2 or management <= 2 (blocking);
- tiers from lulu's rules in src/agents/tiers.py (thresholds 3.75 / 3.0, change buffer 0.25).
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

from src.report.tables import INVESTORS, MARKET_DIR, SCORE_PATHS, SUBSCORES, load_cards, load_universe  # noqa: E402

try:  # the real tier rules (thresholds + change buffer)
    from src.agents.tiers import tier as tier_rule  # noqa: E402
except Exception:  # noqa: BLE001 - scoring package missing: same thresholds, no buffer
    def tier_rule(score, investor, valuation, prev):  # noqa: ARG001
        if score is None or pd.isna(score):
            return "no"
        if score >= 3.75 and not (investor == "buffett" and valuation <= 2):
            return "fit"
        return "watch" if score >= 3.0 else "no"

WEIGHTS = {  # docs/value_lens.md section 4
    "buffett": {"moat": .25, "management": .15, "financials": .20, "valuation": .30, "risk": .05, "understandability": .05},
    "munger": {"moat": .25, "management": .20, "financials": .15, "valuation": .10, "risk": .20, "understandability": .10},
    "duan": {"moat": .30, "management": .25, "financials": .10, "valuation": .10, "risk": .05, "understandability": .20},
}
PROFILE = {  # rough sector profiles for the mock (not a real view)
    "finance": {"moat": 3.6, "management": 3.6, "financials": 3.6, "valuation": 2.8, "risk": 3.4, "understandability": 3.9},
    "chips": {"moat": 3.6, "management": 3.3, "financials": 3.7, "valuation": 2.6, "risk": 2.9, "understandability": 3.0},
    "nuclear": {"moat": 2.7, "management": 3.0, "financials": 2.4, "valuation": 2.6, "risk": 2.5, "understandability": 2.5},
}
VETO = {
    "margin": "Possibly a good business, but no margin of safety at today's price.",
    "integrity": "Management has an integrity problem: does not fit the framework.",
    "circle": "Outside the circle of competence.",
    "understand": "Don't understand it, don't do it.",
    "benfen": "Culture does not fit benfen (本分).",
}
MISSING = ["Ten-year margin history", "Insider ownership share", "Executive pay versus results",
           "Segment revenue for the last five years", "Customer concentration figures"]
CONF = ["low", "medium", "high"]
PREFIX = {"buffett": "bf-", "munger": "mg-", "duan": "dy-"}


def trading_dates(days: int, backtest: int) -> tuple[list[str], list[str]]:
    """(backtest dates, live dates): live = the last `days` price dates; backtest = every 20th before them."""
    prices = MARKET_DIR / "prices.parquet"
    d = None
    if prices.exists():
        try:
            d = pd.read_parquet(prices, columns=["date"])["date"]
            d = pd.to_datetime(d).dt.strftime("%Y-%m-%d").drop_duplicates().sort_values().tolist()
        except Exception as exc:  # noqa: BLE001
            print(f"could not read prices dates ({exc}); using business days")
            d = None
    if not d:
        d = pd.bdate_range(end=pd.Timestamp.today().normalize(), periods=days + 20 * backtest + 5).strftime("%Y-%m-%d").tolist()
    live = d[-days:]
    before = d[:-days]
    bt = [before[-1 - 20 * k] for k in range(backtest) if 20 * k < len(before)][::-1]
    return bt, live


def lens_result(inv: str, subs: dict) -> tuple[float | None, list[str]]:
    """Weighted lens score and vetoes; a blocking veto leaves no score (value_lens.md section 4)."""
    v = []
    if inv == "buffett":
        if subs["management"] <= 1.0:
            return None, [VETO["integrity"]]
        if subs["valuation"] <= 2.0:
            v.append(VETO["margin"])  # not blocking: the score stays, the tier can't be fit
    if inv == "munger" and subs["understandability"] <= 2.0:
        return None, [VETO["circle"]]
    if inv == "duan":
        if subs["understandability"] <= 2.0:
            return None, [VETO["understand"]]
        if subs["management"] <= 2.0:
            return None, [VETO["benfen"]]
    return round(sum(subs[k] * w for k, w in WEIGHTS[inv].items()), 1), v


def build_scores(universe: pd.DataFrame, backtest: list[str], live: list[str], seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    ids = sorted(load_cards())
    by_lens = {i: [c for c in ids if c.startswith(PREFIX[i])] or ids or [f"{PREFIX[i]}mock"] for i in INVESTORS}
    all_cards = ids or ["mock-card"]
    dates = [(d, "backtest") for d in backtest] + [(d, "live") for d in live]
    rows, prev_tier, prev_score = [], {}, {}
    for _, u in universe.iterrows():
        sector = str(u["sector"]).lower()
        prof = next((p for k, p in PROFILE.items() if k in sector), PROFILE["chips"])
        base = {k: float(np.clip(prof[k] + rng.normal(0, 0.8), 1, 5)) for k in SUBSCORES}
        for d, mode in dates:
            base = {k: float(np.clip(v + rng.normal(0, 0.12), 1, 5)) for k, v in base.items()}  # slow drift
            runs = np.clip(np.rint(np.array([base[k] for k in SUBSCORES]) + rng.normal(0, 0.45, (3, len(SUBSCORES)))), 1, 5)
            subs = {k: round(float(runs[:, j].mean()), 1) for j, k in enumerate(SUBSCORES)}
            detail = {k: {"score": subs[k],
                          "evidence": f"MOCK: placeholder evidence for {u['ticker']}'s {k} ({subs[k]:.1f}/5).",
                          "cards": [str(c) for c in rng.choice(all_cards, size=2, replace=False)],
                          "confidence": CONF[int(rng.integers(3))],
                          "scored_by": "code" if k in ("financials", "valuation") else "model"} for k in SUBSCORES}
            detail["understandability"]["how_it_makes_money"] = f"MOCK: how {u['ticker']} makes money, in one sentence."
            key_points = [f"{k.capitalize()} {subs[k]:.1f}/5: MOCK evidence line." for k in SUBSCORES]
            risks = [f"MOCK failure path {n} for {u['ticker']} (likelihood {CONF[int(rng.integers(3))]}, bearable loss)"
                     for n in (1, 2)]
            missing = [str(m) for m in rng.choice(MISSING, size=int(rng.integers(0, 3)), replace=False)]
            for inv in INVESTORS:
                score, vetoes = lens_result(inv, subs)
                key = (u["ticker"], inv)
                prev = prev_tier.get(key)
                tier = tier_rule(score, inv, subs["valuation"], prev)
                lens_cards = [str(c) for c in rng.choice(by_lens[inv], size=min(2, len(by_lens[inv])), replace=False)]
                rows.append({
                    "ticker": u["ticker"], "date": d, "investor": inv,
                    "tier": tier, "score": score, "prev_tier": prev, "tier_changed": prev is not None and prev != tier,
                    "vetoes": json.dumps(vetoes, ensure_ascii=False),
                    "reasoning": (f"MOCK: under the {inv.title()} lens framework {u['ticker']} is '{tier}'"
                                  + (f" at {score:.1f}" if score is not None else " (blocking veto)")
                                  + f"; previous score {prev_score.get(key, 'n/a')}. Placeholder text, not a real result."),
                    "key_points": json.dumps(key_points), "risks": json.dumps(risks),
                    "cited_chunk_ids": json.dumps(list(dict.fromkeys(lens_cards + detail["moat"]["cards"]))),
                    "cited_data_fields": "[]", "stance": None, "confidence": None,
                    **subs,
                    "subscore_detail": json.dumps(detail, ensure_ascii=False),
                    "missing_inputs": json.dumps(missing),
                    "runs": 3, "score_spread": None if score is None else float(rng.choice([0.0, 0.1, 0.1, 0.2, 0.3])),
                    "model": "mock", "mode": mode, "kb_version": "mock", "prompt_key": "mock",
                    "abstained": False, "source": "mock", "as_of": d, "ingested_at": f"{d}T22:00:00Z",
                })
                prev_tier[key] = tier
                prev_score[key] = score
    return pd.DataFrame(rows)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=20, help="live trading days (default 20)")
    ap.add_argument("--backtest", type=int, default=5, help="four-weekly backtest dates before them (default 5, like the real table)")
    # seed 13: with the defaults the latest date has a tier change, a fit-vs-no disagreement and blocking vetoes
    ap.add_argument("--seed", type=int, default=13)
    args = ap.parse_args()

    universe = load_universe()
    bt, live = trading_dates(args.days, args.backtest)
    scores = build_scores(universe, bt, live, args.seed)

    out = SCORE_PATHS["mock"]["scores"]
    out.parent.mkdir(parents=True, exist_ok=True)
    scores.to_parquet(out, index=False)
    last = scores[scores["date"] == live[-1]]
    split = last.groupby("ticker")["tier"].agg(set).map(lambda s: "fit" in s and "no" in s).sum()
    print(f"wrote {len(scores)} rows ({len(universe)} tickers x {len(bt) + len(live)} dates x 3 lenses; "
          f"{len(bt)} backtest, {len(live)} live, {(bt or live)[0]} to {live[-1]}) to {out}")
    print(f"latest date: tiers {last['tier'].value_counts().to_dict()}, {int(last['tier_changed'].sum())} tier changes, "
          f"{int(last['score'].isna().sum())} blocking vetoes, {int(split)} fit-vs-no disagreements; "
          f"all dates: {int(scores['tier_changed'].sum())} tier changes")


if __name__ == "__main__":
    main()
