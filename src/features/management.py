"""Management evidence for the value_lens management subscore (value_lens.md 3.2): capital allocation
record, candour / governance events, insider trading. Facts only, all point-in-time on date d.

python -m src.features.management DATE [TICKER ...]     print the block the model sees

What is measured (and what is not):
- capital allocation, last 5 fiscal years: diluted share count change (split-corrected), buybacks and
  dividends vs free cash flow, buyback timing (how expensive the stock was, against its own history,
  in the years the money was spent), goodwill growth as a rough sign of acquisitions;
- 8-K items over the last 3 years (our filing history starts 2024-01): 4.02 non-reliance /
  restatement, 4.01 auditor change, 2.06 impairment, 2.05 restructuring, 5.02 officer / director changes;
- Form 4, trailing 12 months: open-market purchases (code P) and sales (S), share of sales under a
  10b5-1 plan. Grants, option exercises, tax withholding and gifts are not signals and are ignored.
Not available: pay versus performance, insider ownership share (proxy statements are not parsed).
"""
import sys

import numpy as np
import pandas as pd

from src.common.config import DATA
from src.common.store import read
from src.features import value_lens as VL

INSIDERS = DATA / "derived" / "insider_trades.parquet"
ITEMS = {"4.02": "non-reliance on past financial statements (restatement)", "4.01": "change of auditor",
         "2.06": "material impairment", "2.05": "restructuring or exit costs",
         "5.02": "officer / director change or executive pay arrangement"}
FOREIGN = {"TSM": True, "ASML": True, "CCJ": True}  # file 6-K / 20-F / 40-F: no 8-K items, no Form 4
VAL_METRIC = {"bank": "p_tbv", "insurer": "p_b"}


def _shares(a: pd.DataFrame, splits: pd.DataFrame, t: str) -> pd.Series:
    """Diluted share count per fiscal year (class equivalents for V / BRK-B), with unrestated split
    jumps removed: a year-over-year ratio close to a split that happened in between is divided out."""
    g = lambda c: a[c] if c in a else pd.Series(np.nan, index=a.index)  # noqa: E731
    s = g("classeq_shares").fillna(g("net_income") / g("eps_diluted").where(g("eps_diluted").abs() > 0.01))
    s = s.where(s > 0)
    sp = splits[splits["ticker"] == t]
    out = s.copy()
    for i in range(1, len(s)):
        if not (VL._ok(s.iloc[i]) and VL._ok(s.iloc[i - 1])):
            continue
        # a filing restates only recent years, so an unrestated jump can sit between any two years
        # before the split: test each later split (and their product) against the year-over-year ratio
        later = sp[pd.to_datetime(sp["date"]) > a["fy_end"].iloc[i - 1]]["ratio"].tolist()
        cands = set(later) | ({float(np.prod(later))} if len(later) > 1 else set())
        jump = out.iloc[i] / out.iloc[i - 1]
        for r in cands:
            if abs(jump / r - 1) < 0.15:
                out.iloc[: i] = out.iloc[: i] * r
                break
    return out


def capital_allocation(t: str, d: pd.Timestamp, inp: VL.Inputs, hist: pd.DataFrame) -> dict:
    a = VL.annual(inp.by_ticker[t], d)
    if t in VL.LISTED_FROM:  # before listing: the SPAC shell (its redemptions look like buybacks)
        a = a[a["fy_end"] >= pd.Timestamp(VL.LISTED_FROM[t])]
    a = a.tail(5).reset_index(drop=True)
    if len(a) < 2:
        return {"ca_years": len(a)}
    g = lambda c: a[c] if c in a else pd.Series(np.nan, index=a.index)  # noqa: E731
    sh = _shares(a, inp.splits, t)
    out = {"ca_years": len(a), "ca_from": a["fy_end"].iloc[0].year, "ca_to": a["fy_end"].iloc[-1].year,
           "currency": a["currency"].iloc[0]}
    if VL._ok(sh.iloc[0]) and VL._ok(sh.iloc[-1]):
        yrs = max((a["fy_end"].iloc[-1] - a["fy_end"].iloc[0]).days / 365.25, 1)
        out["share_change"] = sh.iloc[-1] / sh.iloc[0] - 1
        out["share_change_yrs"] = round(yrs)
    bb, dv = g("buybacks").fillna(0).abs(), g("dividends_paid").fillna(0).abs()
    fcf, ni = g("fcf"), g("net_income")
    out |= {"buybacks_sum": float(bb.sum()), "dividends_sum": float(dv.sum()),
            "fcf_sum": float(fcf.sum()) if fcf.notna().any() else None, "ni_sum": float(ni.sum())}
    k = VL.kind(t)
    if k == "general" and out["fcf_sum"]:
        out["payout_of_fcf"] = (out["buybacks_sum"] + out["dividends_sum"]) / out["fcf_sum"] if out["fcf_sum"] > 0 else None
    out["payout_of_ni"] = (out["buybacks_sum"] + out["dividends_sum"]) / out["ni_sum"] if out["ni_sum"] > 0 else None
    # buyback timing: valuation percentile (own history known on d) in each year money was spent
    metric = VAL_METRIC.get(k, "p_fcf")
    h = hist[(hist["ticker"] == t) & (hist["date"] <= d)].dropna(subset=[metric])
    if bb.sum() > 0 and len(h) >= 36:
        pct, w = [], []
        for i, r in a.iterrows():
            yr = h[(h["date"] > r["fy_end"] - pd.DateOffset(years=1)) & (h["date"] <= r["fy_end"])]
            if bb[i] > 0 and len(yr):
                pct.append(float((h[metric] <= yr[metric].mean()).mean()))
                w.append(bb[i])
        if w:
            out["buyback_pct"] = float(np.average(pct, weights=w))
            out["buyback_metric"] = metric
    gw = g("goodwill")
    ta = g("total_assets")
    if gw.notna().sum() >= 2 and VL._ok(ta.iloc[-1]) and ta.iloc[-1] > 0:
        first = gw.first_valid_index()
        out["goodwill_growth_assets"] = float((gw.iloc[-1] - gw.loc[first]) / ta.iloc[-1]) if VL._ok(gw.iloc[-1]) else None
    return out


def events(t: str, d: pd.Timestamp, fl: pd.DataFrame) -> dict:
    if FOREIGN.get(t):
        return {"ev_foreign": True}
    k = fl[(fl["ticker"] == t) & (fl["form"] == "8-K") & (pd.to_datetime(fl["date"]) <= d)
           & (pd.to_datetime(fl["date"]) > d - pd.DateOffset(years=3))]
    since = max(pd.Timestamp("2024-01-01"), d - pd.DateOffset(years=3)).date().isoformat()
    cnt = {i: int(k["items"].fillna("").str.split(",").apply(lambda x: i in x).sum()) for i in ITEMS}
    return {"ev_since": since, **{f"item_{i}": n for i, n in cnt.items()}}


def insiders(t: str, d: pd.Timestamp, ins: pd.DataFrame | None) -> dict:
    if ins is None or ins.empty:
        return {"ins_available": False}
    norm = lambda v: str(v).upper().replace("-", "").replace(".", "").replace("/", "")  # noqa: E731
    alias = {"BRKB": {"BRKA", "BRKB"}}.get(norm(t), {norm(t)})  # Berkshire files under BRK.A
    own = ins["issuer_ticker"].map(norm).isin(alias)  # our company as issuer, not as an owner of others
    x = ins[own & (ins["ticker"] == t) & (pd.to_datetime(ins["as_of"]) <= d)
            & (pd.to_datetime(ins["trade_date"], errors="coerce") > d - pd.DateOffset(years=1))]
    if pd.to_datetime(ins["as_of"]).min() > d - pd.DateOffset(years=1):
        return {"ins_available": False}
    val = (x["shares"] * x["price"]).fillna(0)
    p, s = x[(x["code"] == "P") & (val > 0)], x[(x["code"] == "S") & (val > 0)]  # no price = not a market trade
    return {"ins_available": True, "ins_rows": int((own & (ins["ticker"] == t)).sum()), "buy_n": int(p["insider"].nunique()), "buy_value": float(val[p.index].sum()),
            "sell_n": int(s["insider"].nunique()), "sell_value": float(val[s.index].sum()),
            "sell_plan_share": float(val[s.index][s["plan_10b5_1"].fillna(False).astype(bool)].sum() / val[s.index].sum())
            if val[s.index].sum() > 0 else None,
            "top_buyers": p.groupby(["insider", "position"]).apply(lambda q: float((q["shares"] * q["price"]).sum()), include_groups=False)
            .sort_values(ascending=False).head(2).reset_index().values.tolist() if len(p) else []}


def facts(t: str, d, inp: VL.Inputs, hist: pd.DataFrame, fl: pd.DataFrame, ins: pd.DataFrame | None) -> dict:
    d = pd.Timestamp(d)
    return {"ticker": t, **capital_allocation(t, d, inp, hist), **events(t, d, fl), **insiders(t, d, ins)}


def _money(v, cur="USD"):
    for div, suf in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(v) >= div:
            return f"{v / div:,.1f}{suf} {cur}"
    return f"{v:,.0f} {cur}"


def nth(x: int) -> str:
    return f"{x}{'th' if 10 <= x % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(x % 10, 'th')}"


def render_management(m: dict) -> str:
    L = ["Management record (facts from filings; judge management from these):"]
    if m.get("ca_years", 0) >= 2:
        cur = m["currency"]
        L.append(f"- Capital allocation, fiscal {m['ca_from']}-{m['ca_to']} ({m['ca_years']} years):")
        if "share_change" in m:
            L.append(f"  - Diluted share count {m['share_change'] * 100:+.1f}% over about {m['share_change_yrs']} years "
                     f"({'net buyback' if m['share_change'] < -0.01 else 'net dilution' if m['share_change'] > 0.01 else 'roughly flat'}).")
        L.append(f"  - Buybacks {_money(m['buybacks_sum'], cur)}, dividends {_money(m['dividends_sum'], cur)}"
                 + (f", against free cash flow of {_money(m['fcf_sum'], cur)}" if m.get("fcf_sum") is not None and VL.kind(m['ticker']) == "general" else "")
                 + f" and net income of {_money(m['ni_sum'], cur)}.")
        if m.get("buyback_pct") is not None:
            name = {"p_fcf": "price / free cash flow", "p_tbv": "price / tangible book", "p_b": "price / book"}[m["buyback_metric"]]
            L.append(f"  - Buyback timing: in the years the money was spent, {name} averaged the "
                     f"{nth(round(m['buyback_pct'] * 100))} percentile of its own history (low = bought back when cheap).")
        if m.get("goodwill_growth_assets") is not None:
            L.append(f"  - Goodwill change over the period: {m['goodwill_growth_assets'] * 100:+.1f}% of total assets "
                     "(a large rise usually means acquisitions).")
    else:
        L.append("- Capital allocation: fewer than 2 fiscal years of data.")
    if m.get("ev_foreign"):
        L.append("- Event filings: a foreign private issuer (6-K reports, no 8-K items); not summarised.")
    else:
        ev = [f"{m[f'item_{i}']} x {txt} (8-K item {i})" for i, txt in ITEMS.items() if m.get(f"item_{i}")]
        L.append(f"- 8-K filings since {m['ev_since']}: " + ("; ".join(ev) if ev else "no restatement, auditor change, "
                 "impairment, restructuring or officer change reported") + ".")
    if m.get("ins_available") and m.get("ins_rows") == 0:
        L.append("- Insider trades: no Form 4 filings for this issuer; not available.")
    elif m.get("ins_available"):
        s = f"- Insider trades, last 12 months (Form 4): open-market purchases by {m['buy_n']} insider(s), {_money(m['buy_value'])}"
        if m["top_buyers"]:
            s += " (" + "; ".join(f"{n}, {p}: {_money(v)}" for n, p, v in m["top_buyers"]) + ")"
        s += f"; open-market sales by {m['sell_n']} insider(s), {_money(m['sell_value'])}"
        if m.get("sell_plan_share") is not None:
            s += f", {m['sell_plan_share'] * 100:.0f}% of it on forms marked as pre-arranged 10b5-1 plan trades"
        L.append(s + ". Routine sales are common for executives paid in stock; purchases with own money are the stronger signal.")
    else:
        L.append("- Insider trades: not available for this date.")
    L.append("- Not available: executive pay versus performance, insider ownership share, the company's own "
             "statements about mistakes.")
    return "\n".join(L)


if __name__ == "__main__":
    from src.common.config import universe
    d = sys.argv[1]
    tick = sys.argv[2:] or list(universe()["ticker"])
    inp, hist, fl = VL.Inputs(), pd.read_parquet(VL.HIST), read("filings")
    ins = pd.read_parquet(INSIDERS) if INSIDERS.exists() else None
    for t in tick:
        print(t, "\n" + render_management(facts(t, d, inp, hist, fl, ins)), "\n")
