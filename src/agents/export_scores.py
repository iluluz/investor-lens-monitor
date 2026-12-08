"""value_lens results -> the product's `scores` table, data/market/scores.parquet.

python -m src.agents.export_scores

Format: docs/scores_format_handover.md. One row per ticker x date x investor. The columns the app
already reads keep their names (score is now 1.0 to 5.0); tier, tier change, vetoes and the six
subscores are added. Only results built on the real knowledge base (kb_version "kb-...") are exported.
mode: "live" for daily runs from LIVE_START on, "backtest" for every earlier date: the sampled
backtest dates and the daily backfill from 2026-10-26, scored afterwards with point-in-time inputs
(company names are shown in both, so neither is "blind").
"""
import json
import shutil
from datetime import datetime, timezone

import pandas as pd

from src.agents import lens as L
from src.agents import tiers as T
from src.common.config import DATA

OUT = DATA / "market" / "scores.parquet"
LIVE_START = "2026-12-04"  # first date scored by the daily run on the day itself
BACKUP = DATA / "derived" / "eval" / "scores_stub_backup.parquet"  # the earlier stub-KB table, kept once
NAMES = {"moat": "Moat", "management": "Management", "financials": "Financials", "valuation": "Valuation",
         "risk": "Risk", "understandability": "Understandability"}


def first_sentence(text: str, n: int = 220) -> str:
    t = (text or "").strip()
    cut = t.find(". ")
    t = t[:cut + 1] if 0 < cut < n else t
    return t if len(t) <= n else t[:n - 1].rstrip() + "…"


def rows_for(r, tiers: pd.DataFrame, backtest: set, now: str) -> list[dict]:
    res = json.loads(r.result)
    subs, lenses = res["subscores"], res["lenses"]
    detail = {k: {"score": subs[k]["score"], "evidence": subs[k].get("evidence") or subs[k].get("explanation"),
                  "cards": subs[k].get("cards", []), "confidence": subs[k].get("confidence"),
                  "scored_by": subs[k].get("scored_by", "model")} for k in L.SUBSCORES}
    if "how_it_makes_money" in subs["understandability"]:
        detail["understandability"]["how_it_makes_money"] = subs["understandability"]["how_it_makes_money"]
    key_points = [f"{NAMES[k]} {subs[k]['score']:.1f}/5: {first_sentence(detail[k]['evidence'])}"
                  for k in L.SUBSCORES if subs[k]["score"] is not None]
    risks = [f"{x['path']} (likelihood {x['likelihood']}, {x['outcome']})" for x in subs["risk"].get("failure_paths", [])]
    sub_cards = [c for k in L.SUBSCORES for c in subs[k].get("cards", [])]
    out = []
    for i in L.INVESTORS:
        t = tiers[(tiers["ticker"] == r.ticker) & (tiers["date"] == r.date) & (tiers["investor"] == i)].iloc[0]
        cards = list(dict.fromkeys(lenses[i].get("cards", []) + sub_cards))
        spread = getattr(r, f"{i}_spread", None)
        out.append({
            "ticker": r.ticker, "date": r.date, "investor": i,
            "tier": t["tier"], "score": lenses[i]["score"],
            "prev_tier": t["prev_tier"], "tier_changed": bool(t["changed"]),
            "vetoes": json.dumps(lenses[i]["vetoes"], ensure_ascii=False),
            "reasoning": lenses[i]["conclusion"],
            "key_points": json.dumps(key_points, ensure_ascii=False),
            "risks": json.dumps(risks, ensure_ascii=False),
            "cited_chunk_ids": json.dumps(cards, ensure_ascii=False),
            "cited_data_fields": "[]",
            "stance": None, "confidence": None,
            **{k: subs[k]["score"] for k in L.SUBSCORES},
            "subscore_detail": json.dumps(detail, ensure_ascii=False),
            "missing_inputs": json.dumps(res.get("missing_inputs", []), ensure_ascii=False),
            "runs": int(r.runs) if pd.notna(getattr(r, "runs", None)) else 1,
            "score_spread": None if spread is None or pd.isna(spread) else float(spread),
            "model": r.model, "mode": "backtest" if r.date in backtest or r.date < LIVE_START else "live",
            "kb_version": r.kb_version, "prompt_key": r.prompt_key, "abstained": False,
            "source": "value_lens", "as_of": r.date, "ingested_at": now})
    return out


def main() -> str:
    from src.eval.sample_backtest import DATES
    s = pd.read_parquet(L.OUT)
    s = s[s["kb_version"].str.startswith("kb-") & ~s["abstained"].astype(bool)]
    s = s.drop_duplicates(["ticker", "date"], keep="last")
    tiers = T.history(s)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = [x for r in s.itertuples() for x in rows_for(r, tiers, set(DATES), now)]
    df = pd.DataFrame(rows).sort_values(["date", "ticker", "investor"]).reset_index(drop=True)
    if OUT.exists() and not BACKUP.exists():
        old = pd.read_parquet(OUT)
        if not old["kb_version"].astype(str).str.startswith("kb-").any():  # only the stub-era table
            BACKUP.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(OUT, BACKUP)
    df.to_parquet(OUT, index=False)
    return f"{len(df)} rows, {df['date'].nunique()} dates, runs per row: {sorted(df['runs'].unique())}"


if __name__ == "__main__":
    print(main())
