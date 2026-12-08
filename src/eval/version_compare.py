"""Compare scoring versions on the 5 sampled backtest dates: return signal and style fit (no model calls).

python -m src.eval.version_compare

Versions
  formula      code only: financials + valuation, the four qualitative subscores held at 3
  L10 stub     the first agents (score -100..+100, blind, 17 placeholder principle cards)
  lens, no news  value_lens on Jack's knowledge base, mean of 3 runs, without recent events
                 (the results before news went live, kept in data/derived/eval/scores_nonews.parquet)
  lens, news v1  the same, with 8-K events and the newest 10 headlines (before the 12-08 news fix,
                 kept in data/derived/eval/scores_news_v1.parquet)
  lens           the same, with events v2: governance headlines kept for 30 days and late-filing
                 notices with their narrative (the current version)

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
from src.common.config import DATA, ROOT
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
    nonews = pd.read_parquet(DATA / "derived" / "eval" / "scores_nonews.parquet")
    nonews = nonews[nonews["date"].isin(DATES) & nonews["kb_version"].str.startswith("kb-")].drop_duplicates(["ticker", "date"], keep="last")
    v1 = pd.read_parquet(DATA / "derived" / "eval" / "scores_news_v1.parquet")  # news before the 12-08 fix
    v1 = v1[v1["date"].isin(DATES) & v1["kb_version"].str.startswith("kb-")].drop_duplicates(["ticker", "date"], keep="last")
    stub = pd.read_parquet(DATA / "derived" / "eval" / "scores_stub_backup.parquet")
    stub = stub[stub["date"].isin(DATES) & ~stub["abstained"].astype(bool)].drop_duplicates(["ticker", "date", "investor"], keep="last")
    code = pd.read_parquet(DATA / "derived" / "eval" / "code_scores_h2026w_jackrules.parquet")
    f = E.formula_lenses(code[code["date"].isin(DATES)])
    f = f[f["signal"].str.startswith("formula_")].assign(investor=lambda x: x["signal"].str.replace("formula_", ""), version="formula")
    allv = pd.concat([
        f[["ticker", "date", "investor", "score", "version"]],
        stub[["ticker", "date", "investor", "score"]].assign(version="L10 stub"),
        long(nonews, "lens, no news"),
        long(v1, "lens, news v1"),
        long(lens3, "lens"),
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
    order = {"formula": 0, "L10 stub": 1, "lens, no news": 2, "lens, news v1": 3, "lens": 4}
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
    names = {"formula": "formula only", "L10 stub": "first agents (placeholder cards)",
             "lens, no news": "value_lens, no news (mean of 3 runs)",
             "lens, news v1": "value_lens, news v1: newest 10 headlines (mean of 3 runs)",
             "lens": "value_lens, news v2: + governance headlines, late-filing notices (mean of 3 runs, live)"}
    holder = {"buffett": "Berkshire Hathaway", "munger": "Berkshire Hathaway + Daily Journal", "duan": "H&H International"}
    csv = rep.assign(version=rep["version"].map(names), held_in_13f=rep["lens"].map(lambda i: " ".join(sorted(HELD[i]))),
                     holder_13f_2026_09_30=rep["lens"].map(holder))
    csv.columns = ["version", "lens", "ic_all_24", "ic_within_sector", "style_auc_13f", "held_in_13f", "holder_13f_2026_09_30"]
    csv.round(3).to_csv(ROOT / "docs" / "eval" / "version_compare.csv", index=False, encoding="utf-8-sig")
    benchmarks(lens3, fwd)


def benchmarks(lens3: pd.DataFrame, fwd: pd.DataFrame) -> None:
    """Simple price signals on the same dates, and what is left of each lens once low volatility is removed."""
    f = pd.read_parquet(FROZEN)
    f = f[f["date"].isin(DATES)]
    sig = pd.concat([f[["ticker", "date"]].assign(signal=c, score=f[c]) for c in ("ret_12_1m", "ret_3m", "ret_1m")]
                    + [f[["ticker", "date"]].assign(signal="low_vol_60d", score=-f["vol_60d"])], ignore_index=True)
    a = E.evaluate(sig, fwd)[["signal", "ic"]].rename(columns={"ic": "IC all 24"})
    b = E.evaluate(sig, fwd, "excess_sector")[["signal", "ic"]].rename(columns={"ic": "IC within sector"})
    print("\nprice benchmarks (same dates)")
    print(a.merge(b, on="signal").round(3).to_string(index=False))
    d = lens3.merge(f[["ticker", "date", "vol_60d"]], on=["ticker", "date"])
    rows = []
    for i in L.INVESTORS:
        def resid(g, i=i):
            x, y = (-g["vol_60d"]).rank(), g[f"{i}_score"].rank()
            m = y.notna()
            k = np.polyfit(x[m], y[m], 1)
            return y - (k[0] * x + k[1])
        r = d.groupby("date", group_keys=False).apply(resid)
        s = d[["ticker", "date"]].assign(signal="x", score=r)
        rows.append({"lens": i,
                     "rank corr with low vol": d.groupby("date").apply(lambda g: g[f"{i}_score"].rank().corr((-g["vol_60d"]).rank())).mean(),
                     "IC net of low vol, all 24": E.evaluate(s, fwd)["ic"].iloc[0],
                     "IC net of low vol, within sector": E.evaluate(s, fwd, "excess_sector")["ic"].iloc[0]})
    print("\nlens scores vs low volatility (mean of 3 runs)")
    print(pd.DataFrame(rows).round(3).to_string(index=False))


if __name__ == "__main__":
    main()
