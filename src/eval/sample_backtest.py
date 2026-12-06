"""Sampled backtest of value_lens: 5 non-overlapping dates x 24 companies (billed, ~$0.30).

python -m src.eval.sample_backtest run      score (cached calls are reused), then report
python -m src.eval.sample_backtest report   report only, from stored scores

Dates are 4 weeks apart, so each 4-week forward return is a separate period (honest t-stats).
Inputs are point-in-time: frozen weekly features (tag h2026w), code scores, profiles, management
record, Form 4 trades and knowledge-base cards all filtered to the scoring date.
Retrieval runs one company at a time; model calls run in parallel threads.
Report: IC of each lens score and each subscore vs 4-week forward excess return (all 24, and within
sector), next to the formula-only lenses (qualitative subscores held at 3) on the same dates.
"""
import json
import sys
from concurrent.futures import ThreadPoolExecutor

import anthropic
import pandas as pd

from src.agents import lens as L
from src.agents import tiers as T
from src.common.config import DATA
from src.eval import evaluate as E

DATES = ["2026-07-03", "2026-07-31", "2026-08-28", "2026-09-25", "2026-10-23"]
FROZEN = DATA / "derived" / "frozen" / "h2026w" / "features.parquet"
OUT = DATA / "derived" / "eval"


def run(workers: int = 6) -> None:
    feats = pd.read_parquet(FROZEN)
    client = anthropic.Anthropic()
    for d in DATES:
        ctx = L.context(d)
        todo, rows = [], []
        for t in sorted(feats.loc[feats["date"] == d, "ticker"]):
            p = L.prepare(t, d, ctx, features=feats)
            if p["cpath"].exists():
                rec = json.loads(p["cpath"].read_text(encoding="utf-8"))
                if "parsed" in rec:
                    rows.append(L.to_row(L.assemble(p, rec["parsed"]), p["base"]))
                    continue
            todo.append(p)

        def call(p):
            try:
                resp = client.messages.create(**L.request_params(p["base"]["model"], p["user"]))
            except Exception as e:  # noqa: BLE001
                return L.finish(p, error=f"{type(e).__name__}: {e}")
            return L.finish(p, resp)

        with ThreadPoolExecutor(workers) as ex:
            rows += list(ex.map(call, todo))
        n_abs = sum(r["abstained"] for r in rows)
        print(f"{d}: {len(rows)} scored ({len(todo)} new calls), {n_abs} abstained, saved {L.save(rows)}", flush=True)


def report() -> pd.DataFrame:
    s = pd.read_parquet(L.OUT)
    s = s[s["date"].isin(DATES) & s["kb_version"].str.startswith("kb-") & ~s["abstained"].astype(bool)]
    s = s.drop_duplicates(["ticker", "date"], keep="last")
    sig = []
    for i in L.INVESTORS:
        sig.append(s[["ticker", "date"]].assign(signal=f"claude_{i}", score=s[f"{i}_score"]))
    for k in L.SUBSCORES:
        sig.append(s[["ticker", "date"]].assign(signal=f"sub_{k}", score=s[f"{k}_score"]))
    code = pd.read_parquet(OUT / "code_scores_h2026w_jackrules.parquet")
    f = E.formula_lenses(code[code["date"].isin(DATES)])
    sig.append(f[f["signal"].str.startswith("formula_")])
    sig = pd.concat(sig, ignore_index=True)
    fwd = E.forward_returns(DATES, (4,))
    rep = pd.concat([E.evaluate(sig, fwd).assign(vs="all 24"), E.evaluate(sig, fwd, "excess_sector").assign(vs="within sector")])
    rep = rep[["vs", "signal", "dates", "obs", "ic", "t", "hit", "spread"]]
    rep.to_parquet(OUT / "report_sample5.parquet", index=False)
    pd.set_option("display.width", 200)
    print(rep.round(3).to_string(index=False))
    # tier returns: mean 4-week excess by tier (tiers recomputed date by date with the buffer)
    prev, trows = None, []
    for d in DATES:
        t = T.tiers_for(s[s["date"] == d], prev)
        trows.append(t)
        prev = t
    tt = pd.concat(trows).merge(fwd[fwd["h"] == 4], on=["ticker", "date"])
    print("\nmean 4-week excess return by tier:")
    print(tt.pivot_table(index="investor", columns="tier", values="excess", aggfunc=["mean", "count"]).round(4))
    return rep


if __name__ == "__main__":
    if sys.argv[1] == "run":
        run()
    report()
