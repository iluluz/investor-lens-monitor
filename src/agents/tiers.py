"""Lens score -> tier (docs/tier_display_proposal.md): fit / watch / no, with a change buffer.

fit   = score >= FIT and no veto; Buffett also needs valuation > 2 (a margin of safety)
watch = score >= WATCH (or a Buffett score high enough but valuation <= 2)
no    = score < WATCH, or a blocking veto (no score)
Buffer: a company only changes tier when its score clears the boundary by BUFFER; otherwise it
keeps last period's tier. Thresholds are proposals until PM / Jack confirm.
"""
import json

import pandas as pd

FIT, WATCH, BUFFER = 3.75, 3.0, 0.25  # buffer: src/eval/tier_calibration.py, with the mean of 3 runs a day
INVESTORS = ("buffett", "munger", "duan")
LABEL = {"fit": "fits the framework", "watch": "worth watching", "no": "does not fit"}


def raw_tier(score, investor: str, valuation) -> str:
    if score is None or pd.isna(score):
        return "no"
    if score >= FIT and not (investor == "buffett" and valuation is not None and not pd.isna(valuation) and valuation <= 2):
        return "fit"
    return "watch" if score >= WATCH else "no"


def tier(score, investor: str, valuation, prev: str | None) -> str:
    new = raw_tier(score, investor, valuation)
    if prev is None or new == prev or score is None or pd.isna(score):
        return new
    no_margin = investor == "buffett" and valuation is not None and not pd.isna(valuation) and valuation <= 2
    if prev == "fit" and no_margin:  # the margin of safety is gone: a rule, not noise
        return new
    # only move when the score is clearly past the boundary between prev and new
    order = ["no", "watch", "fit"]
    up = order.index(new) > order.index(prev)
    edge = (FIT if "fit" in (new, prev) and "no" not in (new, prev) else WATCH) if abs(order.index(new) - order.index(prev)) == 1 else None
    if edge is None:  # jumped two tiers: always move
        return new
    return new if (score >= edge + BUFFER if up else score < edge - BUFFER) else prev


def tiers_for(scores: pd.DataFrame, prev: pd.DataFrame | None = None) -> pd.DataFrame:
    """scores: value_lens rows for one date. prev: last tier table (ticker, investor, tier)."""
    pv = {} if prev is None or prev.empty else {(r.ticker, r.investor): r.tier for r in prev.itertuples()}
    rows = []
    for r in scores.itertuples():
        for i in INVESTORS:
            s = getattr(r, f"{i}_score")
            vetoes = json.loads(getattr(r, f"{i}_vetoes") or "[]")
            p = pv.get((r.ticker, i))
            t = tier(s, i, r.valuation_score, p)
            rows.append({"ticker": r.ticker, "date": r.date, "investor": i, "score": s, "tier": t,
                         "prev_tier": p, "changed": p is not None and p != t, "vetoes": json.dumps(vetoes, ensure_ascii=False),
                         "kb_version": r.kb_version, "model": r.model})
    return pd.DataFrame(rows)


def history(scores: pd.DataFrame) -> pd.DataFrame:
    """Tiers for every date in `scores`, oldest first, each date's buffer using the date before."""
    prev, out = None, []
    for _, g in scores.sort_values("date").groupby("date", sort=True):
        t = tiers_for(g, prev)
        out.append(t)
        prev = t
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame()
