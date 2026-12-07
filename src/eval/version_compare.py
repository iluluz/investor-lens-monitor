"""Compare scoring versions on the 5 sampled backtest dates: return signal and style fit (no model calls).

python -m src.eval.version_compare

Versions
  formula      code only: financials + valuation, the four qualitative subscores held at 3
  L10 stub     the first agents (score -100..+100, blind, 17 placeholder principle cards)
  lens 1 run   value_lens on Jack's knowledge base, one run (the first cached run)
  lens 3 runs  value_lens on Jack's knowledge base, mean of 3 runs (the current version)

Return signal: Spearman IC vs 4-week forward excess return, all 24 and within sector.
Style fit: do the companies each investor actually holds (latest 13F in the data, 2026-09-30) score
higher under that investor's lens? AUC: the chance that a held company scores above a not-held one
(0.5 = no relation). Caveat: the model may already know these holdings, so this is a check of style,
not proof of it.
"""
import json

import numpy as np
import pandas as pd

from src.agents import lens as L
from src.common.config import DATA
from src.eval import evaluate as E
from src.eval.sample_backtest import DATES, FROZEN

HELD = {  # 13F 2026-09-30, companies in our universe
    "buffett": {"AXP", "BAC", "CB", "MCO"},                 # Berkshire Hathaway
    "munger": {"AXP", "BAC", "CB", "MCO"},                  # Berkshire (Munger's) + Daily Journal: BAC
    "duan": {"BRK-B", "CRDO", "NVDA"},                      # H&H International
}


def lens_one_run() -> pd.DataFrame:
    feats = pd.read_parquet(FROZEN)
    rows = []
    for d in DATES:
        ctx = L.context(d)
        for t in sorted(feats.loc[feats["date"] == d, "ticker"]):
            p = L.prepare(t, d, ctx, features=feats)
            q = L._cached(p, 0)
            if q["rec"] and "parsed" in q["rec"]:
                rows.append(L.to_row(L.assemble(p, q["rec"]["parsed"]), p["base"]))
    return pd.DataFrame(rows)


def long(s: pd.DataFrame, name: str) -> pd.DataFrame:
    return pd.concat([s[["ticker", "date"]].assign(investor=i, score=s[f"{i}_score"], version=name)
                      for i in L.INVESTORS], ignore_index=True)


def auc(scores: pd.Series, held: pd.Series) -> float:
    a, b = scores[held].dropna(), scores[~held].dropna()
    if a.empty or b.empty:
        return np.nan
    return float(np.mean([(x > y) + 0.5 * (x == y) for x in a for y in b]))


def main() -> None:
    lens3 = pd.read_parquet(L.OUT)
    lens3 = lens3[lens3["date"].isin(DATES) & lens3["kb_version"].str.startswith("kb-")].drop_duplicates(["ticker", "date"], keep="last")
    stub = pd.read_parquet(DATA / "derived" / "eval" / "scores_stub_backup.parquet")
    stub = stub[stub["date"].isin(DATES) & ~stub["abstained"].astype(bool)].drop_duplicates(["ticker", "date", "investor"], keep="last")
    code = pd.read_parquet(DATA / "derived" / "eval" / "code_scores_h2026w_jackrules.parquet")
    f = E.formula_lenses(code[code["date"].isin(DATES)])
    f = f[f["signal"].str.startswith("formula_")].assign(investor=lambda x: x["signal"].str.replace("formula_", ""), version="formula")
    allv = pd.concat([
        f[["ticker", "date", "investor", "score", "version"]],
        stub[["ticker", "date", "investor", "score"]].assign(version="L10 stub"),
        long(lens_one_run(), "lens 1 run"),
        long(lens3, "lens 3 runs"),
    ], ignore_index=True)
    fwd = E.forward_returns(DATES, (4,))
    out = []
    for (v, i), g in allv.groupby(["version", "investor"]):
        sig = g.assign(signal="x")[["ticker", "date", "signal", "score"]]
        ic = E.evaluate(sig, fwd)["ic"].iloc[0]
        ics = E.evaluate(sig, fwd, "excess_sector")["ic"].iloc[0]
        m = g.groupby("ticker")["score"].mean()
        out.append({"version": v, "lens": i, "IC all 24": ic, "IC within sector": ics,
                    "style AUC (13F held)": auc(m, m.index.to_series().isin(HELD[i]))})
    rep = pd.DataFrame(out)
    order = {"formula": 0, "L10 stub": 1, "lens 1 run": 2, "lens 3 runs": 3}
    rep = rep.sort_values(["lens", "version"], key=lambda c: c.map(order) if c.name == "version" else c)
    pd.set_option("display.width", 200)
    print(rep.round(3).to_string(index=False))
    # how different are the three lenses from each other? (mean rank correlation across dates)
    print("\nrank correlation between lenses (mean over dates; lower = the lenses differ more)")
    for v, g in allv.groupby("version"):
        w = g.pivot_table(index=["date", "ticker"], columns="investor", values="score")
        c = w.groupby(level="date").corr(method="spearman")
        pairs = {p: c.xs(p[0], level=1)[p[1]].mean() for p in (("buffett", "munger"), ("buffett", "duan"), ("munger", "duan"))}
        print(f"   {v:12} " + "  ".join(f"{a[0].upper()}-{b[0].upper()} {x:.2f}" for (a, b), x in pairs.items()))
    rep.to_parquet(DATA / "derived" / "eval" / "version_compare.parquet", index=False)


if __name__ == "__main__":
    main()
