"""Code-scored value_lens subscores (Jack's value_lens.md): 3.3 financial quality, 3.4 valuation.

Point-in-time: every number used for a scoring date was public on that date (fundamentals by
as_of, prices up to the date). Rules beyond Jack's tables are the ones proposed in
docs/value_lens_reply_jack.md (short history, negative FCF, insurers) and are marked "proposed".

python -m src.features.value_lens build        monthly valuation history -> data/derived/valuation_history.parquet
python -m src.features.value_lens review DATE  both scores + their inputs for all 24 tickers
"""
import math
import sys

import numpy as np
import pandas as pd

from src.common.config import DATA, RAW, universe
from src.common.store import read
from src.features import fundamentals as FF
from src.features import prices as PF

HIST = DATA / "derived" / "valuation_history.parquet"
BANKS = {"bank", "bank_investment"}
INSURERS = {"insurer", "insurance_conglomerate"}
ADR_RATIO = {"TSM": 5}                   # ordinary shares per ADR (20-F)
LISTED_FROM = {"OKLO": "2024-05-10"}     # earlier prices are the pre-merger SPAC shell
ANNUAL_METRICS = ["net_income", "revenue", "operating_income", "operating_cash_flow", "capex", "dna", "equity",
                  "long_term_debt", "debt_current", "short_term_borrowings", "cash", "goodwill", "intangibles",
                  "preferred_equity", "eps_diluted", "shares_outstanding", "classeq_shares", "net_charge_offs",
                  "loans", "premiums_earned", "claims_incurred", "acquisition_costs", "general_admin",
                  "buybacks", "dividends_paid", "total_assets"]
SHARE_UNITS = {"shares"}


BANK_TABLE = {"AXP"}  # card issuer that lends deposits and borrowings: bank table (Jack, 2026-12-06)
LENDER_MIN_LOANS = 0.30  # peer group for charge-offs: holding companies with loans >= 30% of assets


def kind(ticker: str) -> str:
    sub = universe().set_index("ticker").loc[ticker, "subsector"]
    return "bank" if sub in BANKS or ticker in BANK_TABLE else "insurer" if sub in INSURERS else "general"


def _ok(v) -> bool:
    return v is not None and not (isinstance(v, float) and math.isnan(v))


def _div(a, b):
    return a / b if _ok(a) and _ok(b) and b != 0 else None


# ------------------------------------------------------------------ annual history
def annual(f_t: pd.DataFrame, asof: pd.Timestamp) -> pd.DataFrame:
    """One row per fiscal year known on `asof`; best concept per metric, latest restatement known then."""
    k = f_t[f_t["as_of"] <= asof]
    ni = k[(k["metric"] == "net_income") & k["days"].between(350, 380)]
    if ni.empty:
        return pd.DataFrame()
    cur = ni["unit"].mode().iloc[0]
    ends = []
    for e in sorted(ni["date"].unique()):
        if ends and (e - ends[-1]).days < 300:
            ends[-1] = e
        else:
            ends.append(e)
    rows = []
    for e in ends:
        near = k[(k["date"] - e).abs().dt.days <= 10]
        r = {"fy_end": e, "currency": cur}
        for m in ANNUAL_METRICS:
            g = near[near["metric"] == m]
            g = g[g["days"].between(350, 380)] if m in FF.FLOW else g[g["period_start"].isna()]
            if m == "eps_diluted":
                g = g[g["unit"] == f"{cur}/shares"]
            elif m not in ("shares_outstanding", "classeq_shares"):
                g = g[g["unit"] == cur]
            if g.empty:
                continue
            g = g.sort_values(["prio", "as_of"], ascending=[True, False])
            r[m] = float(g["value"].iloc[0])
            if m == "debt_current":
                r["debt_current_concept"] = g["concept"].iloc[0]
        rows.append(r)
    a = pd.DataFrame(rows)
    g = lambda c: a[c] if c in a else pd.Series(np.nan, index=a.index)  # noqa: E731
    eq = g("equity")
    a["roe"] = g("net_income") / ((eq + eq.shift(1)) / 2).fillna(eq)
    a["fcf"] = g("operating_cash_flow") - g("capex")
    # DebtCurrent already includes short-term borrowings; LongTermDebtCurrent does not
    stb = g("short_term_borrowings").where(g("debt_current_concept").astype(object).ne("DebtCurrent"))
    debt = g("long_term_debt").fillna(0) + g("debt_current").fillna(0) + stb.fillna(0)
    a["net_debt"] = debt - g("cash").fillna(0)
    a["ebitda"] = g("operating_income") + g("dna")
    a["nd_ebitda"] = [nd / eb if _ok(eb) and eb > 0 else (0.0 if nd <= 0 else np.inf) if _ok(nd) else np.nan
                      for nd, eb in zip(a["net_debt"], a["ebitda"])]
    tce = eq - g("goodwill").fillna(0) - g("intangibles").fillna(0) - g("preferred_equity").fillna(0)
    a["rotce"] = g("net_income") / tce.where(tce > 0)
    shares = g("classeq_shares").fillna(g("net_income") / g("eps_diluted").where(g("eps_diluted").abs() > 0.01))
    a["bvps"] = eq / shares.fillna(g("shares_outstanding"))
    a["combined_ratio"] = (g("claims_incurred") + g("acquisition_costs") + g("general_admin")) / g("premiums_earned")
    a["nco_rate"] = g("net_charge_offs") / g("loans")
    return a


def _consecutive_losses(ni: pd.Series) -> bool:
    neg = (ni < 0).astype(int).tolist()
    return any(x and y for x, y in zip(neg, neg[1:]))


def financial_quality(a: pd.DataFrame, k: str, bank_extra: dict | None = None) -> dict:
    """3.3 financial quality on the last 5 fiscal years. Bands are checked 5 -> 4 -> 3, then 1, else 2."""
    last = a.tail(5)
    n = len(last)
    out = {"fq_years": n, "fq_table": k, "fq_missing": []}
    if n < 3:
        return out | {"fq_score": None, "fq_missing": ["fewer than 3 fiscal years"]}
    ni = last["net_income"] if "net_income" in last else pd.Series(dtype=float)
    if k == "general":
        # years with negative equity give a meaningless ROE: left out of the average (Jack, 2026-12-06)
        # ROE uses average equity, so the year after a negative-equity year is distorted too
        eq_all = a["equity"] if "equity" in a else pd.Series(np.nan, index=a.index)
        neg = ((eq_all <= 0) | (eq_all.shift(1) <= 0)).loc[last.index]
        roe, fcf, lev = last["roe"].where(~neg).dropna(), last["fcf"].dropna(), last["nd_ebitda"].iloc[-1]
        if neg.any():
            out |= {"fq_roe_excluded_years": [int(y.year) for y in last.loc[neg, "fy_end"]],
                    "fq_negative_equity_years": [int(y.year) for y in a.loc[eq_all <= 0, "fy_end"]]}
            if len(roe) < 3:
                out |= {"fq_confidence": "low"}
        if roe.empty or fcf.empty:
            return out | {"fq_score": None, "fq_missing": ["ROE or FCF history"]}
        pos, avg = float((fcf > 0).mean()), float(roe.mean())
        out |= {"roe_avg": avg, "roe_min": float(roe.min()), "fcf_pos_share": pos,
                "nd_ebitda_last": None if np.isnan(lev) else float(lev)}
        if np.isnan(lev):
            out["fq_missing"].append("net debt / EBITDA")
            lev = 0.0  # unknown leverage does not block a band; flagged above
        if roe.min() >= 0.20 and pos == 1 and lev <= 1:
            s = 5
        elif avg >= 0.15 and pos >= 0.8 and lev <= 2:
            s = 4
        elif avg >= 0.10 and pos >= 0.6 and lev <= 3:
            s = 3
        elif avg < 0.05 or _consecutive_losses(ni) or lev > 4:
            s = 1
        else:
            s = 2
    elif k == "bank":
        rotce = last["rotce"].dropna()
        if rotce.empty:
            return out | {"fq_score": None, "fq_missing": ["ROTCE history"]}
        be = bank_extra or {}
        cet1, req, med = be.get("cet1"), be.get("cet1_req"), be.get("nco_median")
        nco = be.get("nco_rate_y9c", last["nco_rate"].iloc[-1])  # Y-9C: same definition as the peer median
        out |= {"cet1": cet1, "cet1_req": req, "nco_median": med}
        out["fq_missing"] += [x for x, v in (("CET1 ratio", cet1), ("CET1 requirement", req),
                                             ("peer median charge-off rate", med)) if not _ok(v)]
        avg = float(rotce.mean())
        out |= {"rotce_avg": avg, "rotce_min": float(rotce.min()), "nco_rate_last": nco if _ok(nco) else None}
        cap_ok5 = cet1 >= req + 0.02 if _ok(cet1) and _ok(req) else True   # missing inputs: flagged, not blocking
        cap_ok4 = cet1 > req if _ok(cet1) and _ok(req) else True
        nco_ok5 = nco < med if _ok(nco) and _ok(med) else True
        nco_ok4 = nco <= 2 * med if _ok(nco) and _ok(med) else True  # 2x tolerance (Jack, 2026-12-06)
        if rotce.min() >= 0.15 and cap_ok5 and nco_ok5:
            s = 5
        elif avg >= 0.12 and cap_ok4 and nco_ok4:
            s = 4
        elif avg >= 0.09:
            s = 3
        elif avg < 0.05 or (ni < 0).any():
            s = 1
        else:
            s = 2
    else:  # insurer table: proposed (book value per share growth, ROE, combined ratio)
        bv, roe, cr = last["bvps"].dropna(), last["roe"].dropna(), last["combined_ratio"].dropna()
        if len(bv) < 2 or roe.empty:
            return out | {"fq_score": None, "fq_missing": ["book value per share or ROE history"]}
        yrs = (last.loc[bv.index[-1], "fy_end"] - last.loc[bv.index[0], "fy_end"]).days / 365.25
        cagr = (bv.iloc[-1] / bv.iloc[0]) ** (1 / yrs) - 1 if bv.iloc[0] > 0 and yrs > 0 else None
        avg = float(roe.mean())
        out |= {"bvps_cagr": cagr, "roe_avg": avg, "combined_ratio_avg": float(cr.mean()) if len(cr) else None,
                "fq_rule": "proposed"}
        if cr.empty:
            out["fq_missing"].append("combined ratio")
        c5 = cr.max() < 0.95 if len(cr) else True
        c4 = cr.mean() < 0.97 if len(cr) else True
        c3 = cr.mean() < 1.00 if len(cr) else True
        if cagr is not None and cagr >= 0.10 and avg >= 0.12 and c5:
            s = 5
        elif cagr is not None and cagr >= 0.07 and avg >= 0.10 and c4:
            s = 4
        elif cagr is not None and cagr >= 0.04 and avg >= 0.08 and c3:
            s = 3
        elif cagr is None or cagr < 0 or avg < 0.03 or (ni < 0).any():
            s = 1
        else:
            s = 2
    if n < 5:
        out["fq_missing"].append(f"only {n} fiscal years")
    return out | {"fq_score": s}


# ------------------------------------------------------------------ valuation history
def _raw_close(px_t: pd.Series, splits: pd.DataFrame, t: str) -> pd.Series:
    """yfinance 'close' is split-adjusted; filings report shares as of their date -> undo later splits."""
    f = pd.Series(1.0, index=px_t.index)
    for d, r in splits.loc[splits["ticker"] == t, ["date", "ratio"]].itertuples(index=False):
        f[px_t.index < pd.Timestamp(d)] *= r
    return px_t * f


def shares_at(snap: dict, splits: pd.DataFrame, t: str, d: pd.Timestamp):
    """Share count as reported (class equivalents for V / BRK-B, else cover-page count), scaled for
    splits between the count's date and d. TTM EPS is not used: it mixes pre/post-split quarters."""
    for m in ("classeq_shares", "shares_outstanding"):
        v, at = snap.get(m), snap.get(f"{m}_date")
        if _ok(v) and at is not None:
            sp = splits[(splits["ticker"] == t) & (pd.to_datetime(splits["date"]) > at)
                        & (pd.to_datetime(splits["date"]) <= d)]
            return v * float(np.prod(sp["ratio"])) if len(sp) else v
    return None


def val_row(snap: dict, t: str, price: float, fx: float, shares) -> dict:
    """Market value and multiples (USD) from one fundamentals snapshot + the raw price on that date."""
    if not _ok(shares) or not _ok(price):
        return {}
    mcap = price * shares / ADR_RATIO.get(t, 1)
    usd = lambda v: v / fx if _ok(v) else None  # noqa: E731
    fcf, rev, eq = usd(snap.get("fcf_ttm")), usd(snap.get("revenue_ttm")), usd(snap.get("equity"))
    tbv = None
    if _ok(eq):
        tbv = eq - sum(usd(snap.get(m)) or 0 for m in ("goodwill", "intangibles", "preferred_equity"))
    return {"mcap_usd": mcap, "fcf_usd": fcf, "p_fcf": mcap / fcf if _ok(fcf) and fcf > 0 else None,
            "fcf_yield": fcf / mcap if _ok(fcf) else None, "p_s": mcap / rev if _ok(rev) and rev > 0 else None,
            "p_b": mcap / eq if _ok(eq) and eq > 0 else None, "p_tbv": mcap / tbv if _ok(tbv) and tbv > 0 else None}


class Inputs:
    """Loaded once: facts, prices (raw close), FX, Treasury 10y."""

    def __init__(self):
        self.f = FF.load()
        px = PF.load()
        # PM's Tiingo table starts 2024-12; the 10-year valuation history needs the local yfinance pull
        # for earlier dates (same split-adjusted close; checked equal where they overlap)
        if PF.TMP.exists() and px["source"].ne("yfinance_tmp").any():
            tmp = pd.read_parquet(PF.TMP).assign(date=lambda d: pd.to_datetime(d["date"]))
            first = px.groupby("ticker")["date"].min()
            tmp = tmp[tmp["date"] < tmp["ticker"].map(first).fillna(pd.Timestamp.max)]
            px = pd.concat([tmp, px], ignore_index=True).sort_values(["ticker", "date"])
        self.splits = splits = pd.read_parquet(RAW / "splits_tmp.parquet")
        self.close = {t: _raw_close(g.set_index("date")["close"], splits, t) for t, g in px.groupby("ticker")}
        fx = read("macro_fx")
        fx["date"] = pd.to_datetime(fx["date"])
        self.fx = {c: g.set_index("date")["per_usd"].sort_index() for c, g in fx.groupby("currency")}
        tr = read("macro_treasury")
        tr = tr[tr["tenor"] == "10 Yr"].assign(date=lambda d: pd.to_datetime(d["date"]))
        self.t10 = tr.set_index("date")["yield_pct"].sort_index() / 100
        self.by_ticker = {t: g for t, g in self.f.groupby("ticker")}

    def price(self, t, d):
        s = self.close.get(t)
        if s is None:
            return None
        s = s[:d]
        if s.empty or (d - s.index[-1]).days > 7 or (t in LISTED_FROM and d < pd.Timestamp(LISTED_FROM[t])):
            return None
        return float(s.iloc[-1])

    def fxrate(self, cur, d):
        if cur in (None, "USD"):
            return 1.0
        s = self.fx.get(cur)
        return float(s[:d].iloc[-1]) if s is not None and len(s[:d]) else None

    def valuation_at(self, t, d) -> dict:
        snap = FF.snapshot(self.by_ticker.get(t, self.f.iloc[:0]), t, d)
        fx = self.fxrate(snap.get("currency"), d)
        return val_row(snap, t, self.price(t, d), fx, shares_at(snap, self.splits, t, d)) if fx else {}


def build_history(inp: Inputs | None = None, start: str = "2015-12-31") -> pd.DataFrame:
    inp = inp or Inputs()
    months = pd.date_range(start, pd.Timestamp.today(), freq="ME")
    rows = [{"ticker": t, "date": m, **v} for t in universe()["ticker"] for m in months
            if (v := inp.valuation_at(t, m))]
    h = pd.DataFrame(rows)
    h.to_parquet(HIST, index=False)
    return h


def valuation(t: str, d: pd.Timestamp, inp: Inputs, hist: pd.DataFrame, peers_now: dict) -> dict:
    """3.4: percentile of today's multiple in its own history (10y; >=3y allowed, lower confidence),
    else vs sector peers today (proposed). General: P/FCF, or P/S when FCF <= 0 (proposed).
    Step 2 (general, positive FCF only): FCF yield vs 10y Treasury."""
    k = kind(t)
    now = peers_now.get(t) or {}
    if not now:
        return {"val_score": None, "val_missing": ["price or share count"]}
    metric = "p_tbv" if k == "bank" else "p_b" if k == "insurer" else ("p_fcf" if _ok(now.get("p_fcf")) else "p_s")
    cur = now.get(metric)
    if not _ok(cur):
        return {"val_score": None, "val_missing": [metric], "val_metric": metric}
    h = hist[(hist["ticker"] == t) & (hist["date"] <= d) & (hist["date"] > d - pd.DateOffset(years=10))][metric].dropna()
    hd = hist[(hist["ticker"] == t) & (hist["date"] <= d)].dropna(subset=[metric])["date"]
    years = (d - hd.min()).days / 365.25 if len(hd) else 0
    out = {"val_metric": metric, "val_current": cur, "val_years": round(years, 1), "val_missing": []}
    if years >= 3:
        pct = float((h <= cur).mean())
        out |= {"val_basis": "own history", "val_confidence": "high" if years >= 9.5 else "medium"}
    else:
        sector = universe().set_index("ticker")["sector"]
        peer = [v.get(metric) for p, v in peers_now.items() if p != t and sector[p] == sector[t] and _ok(v.get(metric))]
        if len(peer) < 3:
            return out | {"val_score": None, "val_missing": ["history < 3y and < 3 sector peers"]}
        pct = float((np.array(peer) <= cur).mean())
        out |= {"val_basis": "sector peers (proposed)", "val_confidence": "low"}
    if metric == "p_s" and k == "general":
        out |= {"val_confidence": "low", "val_rule": "negative FCF -> P/S (proposed)"}
    base = 5 if pct <= 0.2 else 4 if pct <= 0.4 else 3 if pct <= 0.6 else 2 if pct <= 0.8 else 1
    adj = 0
    if k == "general" and metric == "p_fcf":
        t10 = inp.t10[:d]
        if len(t10):
            y, r = now["fcf_yield"], float(t10.iloc[-1])
            adj = 1 if y >= r + 0.03 else 0  # bonus only; below-Treasury goes into the Buffett conclusion
            out |= {"fcf_yield": y, "t10": r}
    return out | {"val_pct": pct, "val_base": base, "val_adj": adj, "val_score": int(min(5, max(1, base + adj)))}


def bank_inputs(d: pd.Timestamp, tickers=("JPM", "BAC", "GS", "AXP")) -> dict:
    """CET1 ratio (standardized, latest FR Y-9C public by d), its requirement (Fed table), and the
    net charge-off rate vs the median of all holding companies >= $100B for the same quarter.
    Year-to-date charge-offs are annualized for Q1-Q3."""
    from src.common.config import ROOT
    try:
        b = read("bank_y9c")
    except Exception:  # noqa: BLE001
        return {}
    if b.empty:
        return {}
    b = b[pd.to_datetime(b["as_of"]) <= d].copy()
    if b.empty:
        return {}
    q = pd.to_datetime(b["date"]).dt.month
    b["nco_rate"] = (b["chargeoffs_ytd"] - b["recoveries_ytd"]) / b["loans"] * (12 / q)
    last = b["date"].max()
    peers = b[(b["date"] == last) & (b["loans"] >= LENDER_MIN_LOANS * b["total_assets"])]
    med = float(peers["nco_rate"].median())
    req = pd.read_csv(ROOT / "data" / "bank_cet1_requirements.csv").set_index("ticker")["cet1_req_pct"] / 100
    names = {"AXP": "AMERICAN EXPRESS"}
    out = {}
    for t in tickers:
        mine = b[b["ticker"] == t] if t not in names else b[b["name"].str.contains(names[t], na=False)]
        mine = mine[mine["date"] == last]
        if mine.empty:
            continue
        r = mine.iloc[0]
        out[t] = {"cet1": r["cet1_std_pct"] / 100, "cet1_req": req.get(t), "nco_rate_y9c": r["nco_rate"],
                  "nco_median": med, "y9c_date": last}
    return out


def scores_at(d, inp: Inputs | None = None, hist: pd.DataFrame | None = None, bank_extra: dict | None = None) -> pd.DataFrame:
    """Both code scores for all tickers on date d (point-in-time)."""
    d = pd.Timestamp(d)
    inp = inp or Inputs()
    hist = hist if hist is not None else pd.read_parquet(HIST)
    now = {t: inp.valuation_at(t, d) for t in universe()["ticker"]}
    bank_extra = bank_extra if bank_extra is not None else bank_inputs(d)
    rows = []
    for t in universe()["ticker"]:
        k = kind(t)
        a = annual(inp.by_ticker[t], d)
        fq = financial_quality(a, k, (bank_extra or {}).get(t)) if len(a) else {"fq_score": None, "fq_missing": ["no annual data"]}
        rows.append({"ticker": t, "date": d.date().isoformat(), "table": k, **fq, **valuation(t, d, inp, hist, now)})
    return pd.DataFrame(rows)


if __name__ == "__main__":
    if sys.argv[1] == "build":
        h = build_history()
        print(f"{len(h)} rows, {h['ticker'].nunique()} tickers, {h['date'].min().date()}..{h['date'].max().date()} -> {HIST}")
    else:
        r = scores_at(sys.argv[2])
        pd.set_option("display.width", 250)
        cols = ["ticker", "table", "fq_score", "fq_years", "roe_avg", "rotce_avg", "bvps_cagr", "fcf_pos_share",
                "nd_ebitda_last", "val_score", "val_metric", "val_current", "val_pct", "val_years", "val_basis",
                "val_adj", "fq_missing", "val_missing"]
        print(r[[c for c in cols if c in r]].round(3).to_string(index=False))
