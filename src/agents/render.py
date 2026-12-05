"""Feature row -> text the agent reads.

blind=True (history scoring / evaluation) withholds ticker, name, sector, dates and absolute
amounts, so the model cannot lean on what it remembers about the company or the period
(idea from virattt/ai-hedge-fund). Live daily scoring uses blind=False.
"""
import math

import pandas as pd

from src.common.config import universe

RATIOS = [("revenue_growth_yoy", "Revenue growth YoY (TTM)"), ("net_income_growth_yoy", "Net income growth YoY (TTM)"),
          ("eps_growth_yoy", "EPS growth YoY"), ("gross_margin", "Gross margin"), ("operating_margin", "Operating margin"),
          ("net_margin", "Net margin"), ("fcf_margin", "Free cash flow / revenue"), ("rnd_intensity", "R&D / revenue"),
          ("roe", "Return on equity"), ("roa", "Return on assets"), ("capex_to_ocf", "Capex / operating cash flow"),
          ("nii_share", "Net interest income / revenue"), ("provision_to_revenue", "Credit-loss provision / revenue"),
          ("payout_ratio", "Dividends + buybacks / net income"), ("fcf_yield", "Free cash flow / market value"),
          ("ret_1m", "Price return 1m"), ("ret_3m", "Price return 3m"), ("ret_6m", "Price return 6m"),
          ("ret_12_1m", "Momentum 12-1m"), ("drawdown_52w", "Below 52-week high"), ("vol_60d", "Volatility 60d (ann.)")]
MULTIPLES = [("debt_to_equity", "Long-term debt / equity"), ("equity_to_assets", "Equity / assets"),
             ("pe_ttm", "P/E (TTM)"), ("price_to_book", "Price / book")]
AMOUNTS = [("revenue_ttm", "Revenue TTM"), ("net_income_ttm", "Net income TTM"), ("market_cap_est", "Market value (price x net income / EPS)"), ("fcf_ttm", "Free cash flow TTM"),
           ("shareholder_returns_ttm", "Dividends + buybacks TTM"), ("equity", "Shareholders' equity"),
           ("long_term_debt", "Long-term debt"), ("cash", "Cash")]


BANKS = {"bank", "bank_investment"}
BANK_NA = {"gross_margin", "operating_margin", "fcf_margin", "capex_to_ocf", "rnd_intensity", "fcf_yield"}
NON_BANK_NA = {"nii_share", "provision_to_revenue"}  # bank-only fields: silent when absent elsewhere


def _ok(v) -> bool:
    return v is not None and not (isinstance(v, float) and math.isnan(v))


def _money(v: float, cur: str) -> str:
    for div, suf in ((1e12, "T"), (1e9, "B"), (1e6, "M")):
        if abs(v) >= div:
            return f"{v / div:,.1f}{suf} {cur}"
    return f"{v:,.0f} {cur}"


def render(row: dict, blind: bool = False) -> str:
    lines = []
    if blind:
        lines.append("Company: [withheld]. Dates and absolute amounts withheld; ratios only.")
    else:
        u = universe().set_index("ticker").loc[row["ticker"]]
        lines += [f"Company: {u['name']} ({row['ticker']}), sector {u['sector']} / {u['subsector']}",
                  f"As-of date: {row['date']}; latest fiscal period end in data: {row.get('fund_period_end')}; "
                  f"reporting currency: {row.get('currency')}"]
    lines.append("\nData (field name in brackets):")
    for k, label in RATIOS:
        if _ok(row.get(k)):
            signed = k.startswith(("ret_", "drawdown")) or k.endswith("growth_yoy")
            fmt = f"{row[k] * 100:+.1f}%" if signed else f"{row[k] * 100:.1f}%"
            lines.append(f"- {label} [{k}]: {fmt}")
    for k, label in MULTIPLES:
        if _ok(row.get(k)):
            lines.append(f"- {label} [{k}]: {row[k]:.2f}")
    if not blind:
        cur = row.get("currency") or "USD"
        for k, label in AMOUNTS:
            if _ok(row.get(k)):
                lines.append(f"- {label} [{k}]: {_money(row[k], cur)}")
        if _ok(row.get("close")):
            lines.append(f"- Share price [close]: {row['close']:.2f} USD on {row.get('price_date')}")
    sub = universe().set_index("ticker").loc[row["ticker"], "subsector"]
    na = BANK_NA if sub in BANKS else NON_BANK_NA
    missing = [k for k, _ in RATIOS + MULTIPLES if not _ok(row.get(k)) and k not in na]
    if sub in BANKS:  # stated as a property of banks, not as missing evidence
        lines.append("Not meaningful for a bank (deposits and loans are its raw material): "
                     + ", ".join(sorted(BANK_NA)) + ". Judge it on ROE, ROA, equity/assets, net interest "
                     "income share, credit-loss provisions, payout and price/book instead.")
    if missing:
        lines.append(f"Not available: {', '.join(missing)}")
    return "\n".join(lines)


def principles_block(chunks: list[dict]) -> str:
    return "Retrieved principles (cite by id):\n" + "\n".join(f"- [{c['id']}] {c['text']}" for c in chunks)


BUSINESS = {
    "uranium_miner_fuel": "uranium miner, nuclear fuel supplier, commodity",
    "utility_operator": "power generator and utility, nuclear plants, electricity prices",
    "equipment_reactor_smr": "power equipment and reactor maker, new technology",
    "clean_energy": "solar panel manufacturer",
    "designer": "chip designer, technology",
    "foundry": "contract chip manufacturer, scale",
    "foundry_idm": "integrated chip maker, turnaround",
    "equipment": "chip equipment maker, monopoly supplier",
    "memory": "memory chip maker, commodity cycle",
    "bank": "bank, deposits and loans",
    "bank_investment": "investment bank, trading",
    "payments": "payments network, brand",
    "ratings_data": "credit ratings and data, toll bridge",
    "insurance_conglomerate": "insurance float and conglomerate",
    "insurer": "insurer, underwriting discipline, float",
}


def traits(row: dict) -> list[str]:
    """Plain-language traits of the snapshot, in a fixed order (same row -> same query -> same
    retrieval, which keeps the prompt cache valid). Thresholds are rough by design."""
    g = lambda k: row.get(k) if _ok(row.get(k)) else None  # noqa: E731
    bank = universe().set_index("ticker").loc[row["ticker"], "subsector"] in BANKS
    t = []
    if (g("net_income_ttm") or 0) < 0:
        t.append("unprofitable, speculative")
    if (g("gross_margin") or 0) > 0.6:
        t.append("very high margins, pricing power")
    if g("roe") is not None:
        t.append("high return on capital" if g("roe") > 0.25 else "low return on capital" if g("roe") < 0.08 else None)
    if (g("capex_to_ocf") or 0) > 0.6:
        t.append("capital intensive, heavy capex")
    if not bank and g("fcf_margin") is not None and g("fcf_margin") < 0.05:
        t.append("thin free cash flow")
    if bank and (g("equity_to_assets") or 1) < 0.1:
        t.append("balance sheet leverage, credit risk")
    elif not bank and (g("debt_to_equity") or 0) > 1:
        t.append("high debt")
    if g("revenue_growth_yoy") is not None:
        r = g("revenue_growth_yoy")
        t.append("rapid growth, is it durable" if r > 0.3 else "shrinking revenue" if r < 0 else None)
    if (g("pe_ttm") or 0) > 40:
        t.append("expensive valuation")
    elif 0 < (g("pe_ttm") or 0) < 12:
        t.append("low valuation")
    if (g("drawdown_52w") or 0) < -0.3:
        t.append("sharp price fall, market fear")
    elif (g("ret_12_1m") or 0) > 0.5:
        t.append("strong price rally, popular stock")
    if (g("payout_ratio") or 0) > 0.8:
        t.append("large buybacks and dividends")
    return [x for x in t if x]


def query_for(row: dict) -> str:
    """Retrieval query (English). Never shown to the scoring model, so it may name the business type
    even in blind mode."""
    sub = universe().set_index("ticker").loc[row["ticker"], "subsector"]
    return ", ".join([BUSINESS.get(sub, sub), *traits(row), "moat, management, margin of safety"])
