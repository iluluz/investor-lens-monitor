"""Point-in-time fundamental features: only facts with as_of <= the scoring date are used.

TTM for flow metrics = annual value if the period ends on a fiscal year end, else
latest annual + current YTD - prior-year YTD; fallback = sum of the last 4 quarters.
"""
import pandas as pd

from src.common.store import read
from src.ingest.sec import METRICS

FLOW = {"revenue", "net_income", "operating_income", "gross_profit", "operating_cash_flow", "capex", "rnd",
        "eps_diluted", "dividends_paid", "buybacks", "interest_expense", "net_interest_income",
        "noninterest_income", "credit_loss_provision", "dna", "net_charge_offs", "premiums_earned",
        "claims_incurred", "acquisition_costs", "general_admin"}
INSTANT = {"equity", "total_assets", "total_liabilities", "long_term_debt", "cash", "shares_outstanding",
           "debt_current", "short_term_borrowings", "goodwill", "intangibles", "preferred_equity", "loans"}
PRIORITY = {m: {c: i for i, c in enumerate(cands)} for m, cands in METRICS.items()}


def load() -> pd.DataFrame:
    f = read("fundamentals").copy()
    f["date"] = pd.to_datetime(f["date"])
    f["period_start"] = pd.to_datetime(f["period_start"].replace("", None))
    f["as_of"] = pd.to_datetime(f["as_of"])
    f["days"] = (f["date"] - f["period_start"]).dt.days
    f["prio"] = [PRIORITY[m].get((t, c), 99) for m, t, c in zip(f["metric"], f["taxonomy"], f["concept"])]
    return f


def _pick_concept(g: pd.DataFrame) -> pd.DataFrame:
    """One unit per metric (that of the most recent fact); per period the best-priority concept, and
    within it the latest restatement known. Concepts are alternatives for the same quantity, so a
    filer switching tags (e.g. NVDA capex, 2019) still gives a continuous series."""
    best = g.sort_values(["date", "prio"], ascending=[False, True]).iloc[0]
    g = g[g["unit"] == best["unit"]]
    return g.sort_values(["prio", "as_of"], ascending=[True, False]).drop_duplicates(["period_start", "date"], keep="first")


def _ttm(g: pd.DataFrame, end: pd.Timestamp):
    """TTM ending at `end` from duration facts g (one concept)."""
    at = g[g["date"] == end]
    ann = at[at["days"].between(350, 380)]
    if len(ann):
        return float(ann["value"].iloc[0])
    ytd = at[at["days"].between(80, 300)].sort_values("days")
    annuals = g[g["days"].between(350, 380) & (g["date"] < end)].sort_values("date")
    if len(ytd) and len(annuals):
        y = ytd.iloc[-1]
        prior_end = end - pd.Timedelta(days=364)
        p = g[(g["date"] - prior_end).abs().dt.days.le(10) & (g["days"] - y["days"]).abs().le(10)]
        if len(p):
            return float(annuals["value"].iloc[-1] + y["value"] - p["value"].iloc[0])
    q = g[g["days"].between(80, 100) & (g["date"] <= end) & (g["date"] > end - pd.Timedelta(days=370))]
    if len(q) == 4:
        return float(q["value"].sum())
    return None


def snapshot(f: pd.DataFrame, ticker: str, asof: pd.Timestamp) -> dict:
    """Fundamental features for one ticker as known on `asof`."""
    known = f[(f["ticker"] == ticker) & (f["as_of"] <= asof)]
    out = {"ticker": ticker, "date": asof.date().isoformat()}
    vals, prev, meta = {}, {}, {}
    for m, g in known.groupby("metric"):
        g = _pick_concept(g)
        if m in FLOW:
            ends = sorted(g.loc[g["days"] >= 80, "date"].unique())
            if not ends:
                continue
            end = ends[-1]
            vals[m] = _ttm(g, end)
            ly = [e for e in ends if abs((e - (end - pd.Timedelta(days=364))).days) <= 20]
            prev[m] = _ttm(g, ly[-1]) if ly else None
        else:
            gi = g[g["period_start"].isna()].sort_values("date")
            if gi.empty:
                continue
            end = gi["date"].iloc[-1]
            vals[m] = float(gi["value"].iloc[-1])
            ly = gi[(gi["date"] - (end - pd.Timedelta(days=364))).abs().dt.days.le(20)]
            prev[m] = float(ly["value"].iloc[-1]) if len(ly) else None
        meta[m] = (end, g["unit"].iloc[0], g["concept"].iloc[0])
    if not vals:
        return out

    def ratio(a, b):
        return a / b if a is not None and b not in (None, 0) else None

    def growth(m):
        a, b = vals.get(m), prev.get(m)
        return a / b - 1 if a is not None and b not in (None, 0) and b > 0 else None

    rev, ni, eq = vals.get("revenue"), vals.get("net_income"), vals.get("equity")
    ocf, capex = vals.get("operating_cash_flow"), vals.get("capex")
    fcf = ocf - capex if ocf is not None and capex is not None else None
    avg_eq = (eq + prev["equity"]) / 2 if eq is not None and prev.get("equity") else eq
    out.update({
        "currency": (meta.get("revenue") or meta.get("net_income") or (None, None))[1],
        "fund_period_end": max(meta[m][0] for m in ("revenue", "net_income", "equity") if m in meta).date().isoformat()
        if any(m in meta for m in ("revenue", "net_income", "equity")) else None,
        "revenue_ttm": rev, "net_income_ttm": ni, "fcf_ttm": fcf, "eps_ttm": vals.get("eps_diluted"),
        "equity": eq, "total_assets": vals.get("total_assets"), "long_term_debt": vals.get("long_term_debt"),
        "cash": vals.get("cash"),
        "revenue_growth_yoy": growth("revenue"), "net_income_growth_yoy": growth("net_income"),
        "eps_growth_yoy": growth("eps_diluted"),
        "gross_margin": ratio(vals.get("gross_profit"), rev), "operating_margin": ratio(vals.get("operating_income"), rev),
        "net_margin": ratio(ni, rev), "fcf_margin": ratio(fcf, rev), "rnd_intensity": ratio(vals.get("rnd"), rev),
        "roe": ratio(ni, avg_eq), "roa": ratio(ni, vals.get("total_assets")),
        "debt_to_equity": ratio(vals.get("long_term_debt"), eq),
        "equity_to_assets": ratio(eq, vals.get("total_assets")),
        "capex_to_ocf": ratio(capex, ocf),
        "shareholder_returns_ttm": sum(v for v in (vals.get("dividends_paid"), vals.get("buybacks")) if v) or None,
        # bank lens: FCF/capex/gross margin are not meaningful for banks; these are
        "nii_share": ratio(vals.get("net_interest_income"), rev),
        "provision_to_revenue": ratio(vals.get("credit_loss_provision"), rev),
    })
    out["payout_ratio"] = ratio(out["shareholder_returns_ttm"], ni) if ni and ni > 0 else None
    # raw inputs for the value_lens valuation history (market value, tangible book)
    for m in ("goodwill", "intangibles", "preferred_equity", "classeq_shares", "shares_outstanding"):
        out[m] = vals.get(m)
    for m in ("classeq_shares", "shares_outstanding"):
        out[f"{m}_date"] = meta[m][0] if m in meta else None
    return out
