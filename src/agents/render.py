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
          ("net_margin", "Net margin"), ("fcf_margin", "Free-cash-flow margin"), ("rnd_intensity", "R&D / revenue"),
          ("roe", "Return on equity"), ("roa", "Return on assets"), ("capex_to_ocf", "Capex / operating cash flow"),
          ("ret_1m", "Price return 1m"), ("ret_3m", "Price return 3m"), ("ret_6m", "Price return 6m"),
          ("ret_12_1m", "Momentum 12-1m"), ("drawdown_52w", "Below 52-week high"), ("vol_60d", "Volatility 60d (ann.)")]
MULTIPLES = [("debt_to_equity", "Long-term debt / equity"), ("equity_to_assets", "Equity / assets"),
             ("pe_ttm", "P/E (TTM)")]
AMOUNTS = [("revenue_ttm", "Revenue TTM"), ("net_income_ttm", "Net income TTM"), ("fcf_ttm", "Free cash flow TTM"),
           ("shareholder_returns_ttm", "Dividends + buybacks TTM"), ("equity", "Shareholders' equity"),
           ("long_term_debt", "Long-term debt"), ("cash", "Cash")]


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
    missing = [k for k, _ in RATIOS + MULTIPLES if not _ok(row.get(k))]
    if missing:
        lines.append(f"Not available: {', '.join(missing)}")
    return "\n".join(lines)


def principles_block(chunks: list[dict]) -> str:
    return "Retrieved principles (cite by id):\n" + "\n".join(f"- [{c['id']}] {c['text']}" for c in chunks)


def query_for(row: dict) -> str:
    u = universe().set_index("ticker").loc[row["ticker"]]
    return f"{u['sector']} {u['subsector']} business quality, moat, capital allocation, valuation"
