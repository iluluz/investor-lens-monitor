"""Do higher scores come before better returns? One framework for every signal.

python -m src.eval.evaluate [tag]      (tag = frozen run, default h2026w: 23 Fridays 2026-07-03..12-04)

Input: any table (ticker, date, signal, score). Signals evaluated here:
- baselines: momentum (12-1m return), value (FCF yield), code subscores (financial quality, valuation)
- formula-only lenses: Jack's weights with the 4 qualitative subscores held at 3 (no LLM)
- stored LLM scores (scores table), one signal per investor / mode / kb_version
Metrics per signal and horizon (1, 4, 12 weeks; return in excess of the 24-stock equal-weight mean):
- IC: Spearman correlation between score and forward excess return across stocks, per date, averaged
- t: IC mean / sd * sqrt(dates). Weekly dates overlap for 4w/12w horizons, so t_nonoverlap uses only
  dates at least one horizon apart (fewer dates, honest)
- hit: share of (stock, date) where above-median score and above-mean return agree
- spread: mean excess return of the top third minus the bottom third by score
23 weekly dates and 24 stocks is a small sample: read these as indications, not proof.
"""
import sys

import numpy as np
import pandas as pd

from src.common.config import DATA, ROOT
from src.features import prices as PF

OUT = DATA / "derived" / "eval"
HORIZONS = (1, 4, 12)
WEIGHTS = {  # value_lens.md section 4
    "buffett": {"moat": .25, "management": .15, "financials": .20, "valuation": .30, "risk": .05, "understandability": .05},
    "munger": {"moat": .25, "management": .20, "financials": .15, "valuation": .10, "risk": .20, "understandability": .10},
    "duan": {"moat": .30, "management": .25, "financials": .10, "valuation": .10, "risk": .05, "understandability": .20},
}


def forward_returns(dates: list[str], horizons=HORIZONS) -> pd.DataFrame:
    px = PF.load()
    last_day = px["date"].max()
    rows = []
    for t, g in px.groupby("ticker"):
        s = g.set_index("date")["adj_close"].dropna()
        for d in dates:
            d0 = pd.Timestamp(d)
            p0 = s[:d0]
            if p0.empty:
                continue
            for h in horizons:
                d1 = d0 + pd.Timedelta(weeks=h)
                if d1 > last_day:
                    continue
                rows.append({"ticker": t, "date": d, "h": h, "ret": float(s[:d1].iloc[-1] / p0.iloc[-1] - 1)})
    f = pd.DataFrame(rows)
    f["excess"] = f["ret"] - f.groupby(["date", "h"])["ret"].transform("mean")
    # within-sector version: is the signal more than a bet on which sector does well?
    from src.common.config import universe
    f = f.merge(universe()[["ticker", "sector"]], on="ticker")
    f["excess_sector"] = f["ret"] - f.groupby(["date", "h", "sector"])["ret"].transform("mean")
    return f


def _ic(g: pd.DataFrame) -> float:
    if g["score"].nunique() < 2 or len(g) < 5:
        return np.nan
    return g["score"].rank().corr(g["excess"].rank())


def evaluate(signals: pd.DataFrame, fwd: pd.DataFrame, target: str = "excess") -> pd.DataFrame:
    """target='excess' (vs all 24) or 'excess_sector' (vs own sector; scores ranked within sector)."""
    m = signals.dropna(subset=["score"]).merge(fwd, on=["ticker", "date"])
    m["excess"] = m[target]
    if target == "excess_sector":  # rank scores within sector so the sector mix cannot drive the IC
        m["score"] = m["score"] - m.groupby(["signal", "date", "h", "sector"])["score"].transform("mean")
    out = []
    for (sig, h), g in m.groupby(["signal", "h"]):
        ic = g.groupby("date").apply(_ic, include_groups=False).dropna()
        dates = sorted(ic.index)
        keep, last = [], None
        for d in dates:  # non-overlapping subsample
            if last is None or (pd.Timestamp(d) - pd.Timestamp(last)).days >= 7 * h:
                keep.append(d)
                last = d
        icn = ic[keep]
        med = g.groupby("date")["score"].transform("median")
        hit = ((g["score"] > med) == (g["excess"] > 0))[g["score"] != med].mean()
        q = g.groupby("date")["score"].rank(pct=True)
        spread = g.loc[q > 2 / 3].groupby("date")["excess"].mean() - g.loc[q <= 1 / 3].groupby("date")["excess"].mean()
        out.append({"signal": sig, "h_weeks": h, "dates": len(ic), "obs": len(g),
                    "ic": ic.mean(), "t": ic.mean() / ic.std() * np.sqrt(len(ic)) if len(ic) > 2 and ic.std() > 0 else np.nan,
                    "dates_nonoverlap": len(icn),
                    "t_nonoverlap": icn.mean() / icn.std() * np.sqrt(len(icn)) if len(icn) > 2 and icn.std() > 0 else np.nan,
                    "hit": hit, "spread": spread.mean()})
    return pd.DataFrame(out).sort_values(["h_weeks", "ic"], ascending=[True, False])


def formula_lenses(code: pd.DataFrame) -> pd.DataFrame:
    """Lens score with the qualitative subscores held at 3: what the formula alone says."""
    rows = []
    for inv, w in WEIGHTS.items():
        s = 3 * (w["moat"] + w["management"] + w["risk"] + w["understandability"]) \
            + w["financials"] * code["fq_score"] + w["valuation"] * code["val_score"]
        rows.append(code[["ticker", "date"]].assign(signal=f"formula_{inv}", score=s))
    rows.append(code[["ticker", "date"]].assign(signal="code_financial_quality", score=code["fq_score"]))
    rows.append(code[["ticker", "date"]].assign(signal="code_valuation", score=code["val_score"]))
    return pd.concat(rows, ignore_index=True)


def signals_for(tag: str) -> tuple[pd.DataFrame, list[str]]:
    import json
    from src.features import value_lens as VL
    m = json.loads((ROOT / "data" / "runs" / f"{tag}.json").read_text(encoding="utf-8"))
    dates = m["dates"]
    feat = pd.read_parquet(DATA / "derived" / "frozen" / tag / "features.parquet")
    sig = [feat[["ticker", "date"]].assign(signal="baseline_momentum_12_1m", score=feat["ret_12_1m"]),
           feat[["ticker", "date"]].assign(signal="baseline_value_fcf_yield", score=feat["fcf_yield"])]
    cache = OUT / f"code_scores_{tag}.parquet"
    if cache.exists():
        code = pd.read_parquet(cache)
    else:
        inp, hist = VL.Inputs(), pd.read_parquet(VL.HIST)
        code = pd.concat([VL.scores_at(d, inp, hist) for d in dates], ignore_index=True)
        code.to_parquet(cache, index=False)
    sig.append(formula_lenses(code))
    sc = DATA / "market" / "scores.parquet"
    if sc.exists():
        s = pd.read_parquet(sc)
        s = s[~s["abstained"] & s["date"].isin(dates)]
        s["signal"] = "llm_" + s["investor"] + "_" + s["mode"] + "_" + s["kb_version"] + "_" + s["model"]
        sig.append(s[["ticker", "date", "signal", "score"]])
    return pd.concat(sig, ignore_index=True), dates


if __name__ == "__main__":
    tag = sys.argv[1] if len(sys.argv) > 1 else "h2026w"
    OUT.mkdir(parents=True, exist_ok=True)
    sig, dates = signals_for(tag)
    fwd = forward_returns(dates)
    rep = pd.concat([evaluate(sig, fwd).assign(vs="all"), evaluate(sig, fwd, "excess_sector").assign(vs="sector")])
    rep.to_parquet(OUT / f"report_{tag}.parquet", index=False)
    pd.set_option("display.width", 200)
    print(rep.round(3).to_string(index=False))
