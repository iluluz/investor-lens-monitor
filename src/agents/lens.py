"""value_lens scoring (Jack's value_lens.md): one model call per company and date.

Division of labour (value_lens.md sections 3-5):
- code: financial quality and valuation scores (src.features.value_lens), the three lens scores
  (weights) and every veto rule; the model cannot change any of them;
- model: the four qualitative subscores (moat, management, risk, understandability) with evidence,
  cards and confidence, explanations of the two code scores, a conclusion per lens, a comparison.

python -m src.agents.lens show TICKER DATE      print the prompt, no call (free)
python -m src.agents.lens run DATE T1 T2 ...    live calls (billed: get the go-ahead first)

Output rows go to data/derived/value_lens/scores.parquet (local until the scores schema for the
new format is agreed). Calls are cached in llm_cache like score.py, keyed on the full prompt.
"""
import hashlib
from functools import lru_cache
import json
import re
import sys
from datetime import datetime, timezone

import anthropic
import pandas as pd

from src.agents.render import query_for, render
from src.agents.score import CACHE, feature_row, model_name
from src.common.config import DATA
from src.common.store import read
from src.features import management as MG
from src.features import profiles as PR
from src.features import recent_events as RE
from src.features import value_lens as VL

try:  # Jack's knowledge base (needs the local card index: python kb_pipeline/build_cards_index.py)
    from src.kb import KB_VERSION, search_kb
except ImportError:
    from src.agents.cards_stub import KB_VERSION, search_kb
SUB_FOCUS = {  # what each qualitative subscore asks of the principles (appended to the company's traits)
    "moat": "durable competitive advantage, pricing power, margins under competition",
    "management": "capital allocation, buybacks, honesty, incentives, culture of doing the right thing",
    "risk": "how this investment could fail, permanent loss of capital, leverage, incentive problems",
    "understandability": "circle of competence, can the business be understood, certainty in ten years",
}

OUT = DATA / "derived" / "value_lens" / "scores.parquet"
INVESTORS = ("buffett", "munger", "duan")
QUAL = ("moat", "management", "risk", "understandability")
SUBSCORES = ("moat", "management", "financials", "valuation", "risk", "understandability")
WEIGHTS = {  # value_lens.md section 4
    "buffett": {"moat": .25, "management": .15, "financials": .20, "valuation": .30, "risk": .05, "understandability": .05},
    "munger": {"moat": .25, "management": .20, "financials": .15, "valuation": .10, "risk": .20, "understandability": .10},
    "duan": {"moat": .30, "management": .25, "financials": .10, "valuation": .10, "risk": .05, "understandability": .20},
}
DISCLAIMER = ("This analysis applies the publicly stated investment frameworks of three investors; it does not "
              "represent their own views and is not investment advice. 本分析借鉴三位投资者公开的投资框架推演得出,"
              "不代表他们本人的观点,也不构成投资建议。")

SYSTEM = """You analyse one company from a long-term owner's point of view, using the investment
frameworks of Warren Buffett, Charlie Munger and Duan Yongping. You score six subscores 1-5; code then
applies each investor's weights and veto rules.

What you do not do:
- Never present a view as the person's own. Write "under Buffett's framework", never "Buffett thinks".
- Never invent quotations. Cite principles only by the card_id of the cards given; if no card fits, cite none.
- No buy, sell, hold or price-target language. No short-term price calls; news matters only if it could
  change the long-term judgement. A headline is press, not fact: let it move a subscore only when it
  reports something about the business itself (a delayed or restated filing, a probe of management, a
  lost customer or licence, a large deal), and name it by date, e.g. "news of 2026-12-04".
- Use only the figures in the input. Do not add numbers from memory and do not compute new figures.
- Treat the as-of date as today; use no knowledge of anything after it.
- Plain English for a general reader ("return on equity of 18%", not "roe"). A Chinese term needs an
  English gloss.

Scoring rubrics (integer 1-5; for each: evidence first, then the score):

moat (business model and moat): sources are brand, network effects, switching costs, scale cost
advantage, franchise or licence.
5 two or more durable advantages; margins and market position held or improved over 10 years;
  rivals spending heavily have failed to dent it
4 at least one clear durable advantage; stable margins; competition present but manageable
3 an advantage that is under clear attack, or heavy dependence on one product cycle
2 weak advantage, competes mainly on price; margins falling
1 commodity business, no pricing power
Evidence must say where the advantage comes from, the margin or share trend, and who is eroding it.

management (management and culture): capital allocation record, candour, alignment with shareholders;
also Duan's benfen (本分: doing the right thing, user-first, not short-termist).
5 excellent capital allocation (buybacks when cheap, acquisitions that paid off); admits mistakes;
  high insider ownership, sensible pay; concrete evidence of a user-first, long-term culture
4 capital allocation broadly sensible; candid; no obvious conflicts
3 mixed record, or not enough information to judge
2 clearly failed large acquisitions or buybacks at highs; pay disconnected from results; spin
1 a record of integrity problems, or incentives clearly against shareholders
Judge management mainly from the "Management record" block (capital allocation, buyback timing, 8-K
events, insider trades). Items listed there as not available are not evidence either way.
If information is thin, score 3 with low confidence.

risk (main risks, by inversion; HIGHER score = LOWER risk). First list the 3 most likely failure
paths, each with path, likelihood (low / medium / high), outcome (bearable loss or permanent loss
of capital) and evidence. Then:
5 no path to permanent capital loss found
4 a permanent-loss path exists but is unlikely
3 a medium-likelihood permanent-loss path, or several likely but bearable risks
2 a high-likelihood permanent-loss path
1 a high-likelihood permanent-loss path with early signs already visible
Set incentive_issue true only if management or staff incentives lead to behaviour that harms
shareholders or users, with evidence.

understandability (understandability and certainty): Duan's "don't invest in what you don't
understand" (不懂不做) and Munger's circle of competence.
5 simple business, clear revenue sources; the core business in 10 years can be described with confidence
4 more complex but understandable; the main business in 10 years can roughly be judged
3 part of revenue depends on hard-to-judge factors (technology path, regulation)
2 most revenue depends on hard-to-judge factors
1 depends on immature technology or unsettled regulation; the shape in 10 years cannot be judged
Write how_it_makes_money in at most three sentences. If three sentences cannot explain it, the score
cannot exceed 3.

financials and valuation are scored by code. You only explain them, from the code details given,
in two or three sentences each. Do not argue with the code score.

Each qualitative subscore needs specific evidence, at least one card_id from the cards listed for it,
and a confidence (high / medium / low) with a one-sentence reason.

Lens weights (code applies them; listed so your conclusions are consistent):
moat 25/25/30, management 15/20/25, financials 20/15/10, valuation 30/10/10, risk 5/20/5,
understandability 5/10/20 (Buffett / Munger / Duan, %).
Veto rules (code applies them):
- Buffett: valuation <= 2 -> score kept, conclusion notes "possibly a good business, but no margin of
  safety at today's price"; management = 1 -> no score, "integrity concerns, outside the framework".
- Munger: incentive_issue -> score kept, flagged "incentive problems"; understandability <= 2 -> no score,
  "outside the circle of competence".
- Duan: understandability <= 2 -> no score, "don't understand it, don't invest (不懂不做)";
  management <= 2 -> no score, "culture does not fit benfen (本分)".

Lens conclusions: 3-5 sentences each, written to agree with the weights and vetoes above, citing at
least one card listed for that lens (card ids go in the cards field, not in the prose; do not restate
the weights, code applies them). When the free cash flow yield is below the 10-year Treasury
yield, the Buffett conclusion must state both numbers (e.g. "free cash flow yield 3.1%, below the
10-year Treasury at 5.08%") and say that this makes the opportunity cost of owning it high.
comparison: which
subscores drive the differences between the three lenses.
missing_inputs: list any of the four input parts (profile, financials, cards, events) that are
missing or too thin, and any subscore you cannot judge."""

SUB = {"type": "object", "properties": {
    "evidence": {"type": "string"}, "score": {"type": "integer", "enum": [1, 2, 3, 4, 5]},
    "cards": {"type": "array", "items": {"type": "string"}},
    "confidence": {"type": "string", "enum": ["high", "medium", "low"]}, "confidence_reason": {"type": "string"}},
    "required": ["evidence", "score", "cards", "confidence", "confidence_reason"], "additionalProperties": False}
PATH = {"type": "object", "properties": {
    "path": {"type": "string"}, "likelihood": {"type": "string", "enum": ["low", "medium", "high"]},
    "outcome": {"type": "string", "enum": ["bearable loss", "permanent loss"]}, "evidence": {"type": "string"}},
    "required": ["path", "likelihood", "outcome", "evidence"], "additionalProperties": False}
RISK = {"type": "object", "properties": {
    "failure_paths": {"type": "array", "items": PATH}, "incentive_issue": {"type": "boolean"},
    **{k: SUB["properties"][k] for k in ("score", "cards", "confidence", "confidence_reason")}},
    "required": ["failure_paths", "incentive_issue", "score", "cards", "confidence", "confidence_reason"],
    "additionalProperties": False}
UND = {"type": "object", "properties": {"how_it_makes_money": {"type": "string"}, **SUB["properties"]},
       "required": ["how_it_makes_money", *SUB["required"]], "additionalProperties": False}
LENS = {"type": "object", "properties": {"conclusion": {"type": "string"},
                                         "cards": {"type": "array", "items": {"type": "string"}}},
        "required": ["conclusion", "cards"], "additionalProperties": False}
OUTPUT_SCHEMA = {"type": "object", "properties": {
    "missing_inputs": {"type": "array", "items": {"type": "string"}},
    "moat": SUB, "management": SUB, "risk": RISK, "understandability": UND,
    "financials_explanation": {"type": "string"}, "valuation_explanation": {"type": "string"},
    "lenses": {"type": "object", "properties": {i: LENS for i in INVESTORS},
               "required": list(INVESTORS), "additionalProperties": False},
    "comparison": {"type": "string"}},
    "required": ["missing_inputs", "moat", "management", "risk", "understandability", "financials_explanation",
                 "valuation_explanation", "lenses", "comparison"], "additionalProperties": False}


# ---------- input package ----------

def _pct(v):
    return f"{v * 100:.1f}%" if VL._ok(v) else "n/a"


def code_block(c: dict) -> str:
    """The two code scores and the facts behind them, in words."""
    lines = ["Code-scored subscores (fixed; explain, do not change):"]
    fq = c.get("fq_score")
    t = c.get("table")
    if fq is None:
        lines.append(f"- financials: NOT SCORED (missing: {', '.join(c.get('fq_missing') or [])})")
    else:
        det = {"general": f"5-year average return on equity {_pct(c.get('roe_avg'))}, lowest year {_pct(c.get('roe_min'))}; "
                          f"free cash flow positive in {_pct(c.get('fcf_pos_share'))} of years; "
                          f"net debt / EBITDA latest {format(c['nd_ebitda_last'], '.1f') if VL._ok(c.get('nd_ebitda_last')) else 'n/a'}",
               "bank": f"5-year average return on tangible equity {_pct(c.get('rotce_avg'))}, lowest {_pct(c.get('rotce_min'))}; "
                       f"CET1 ratio {_pct(c.get('cet1'))} vs requirement {_pct(c.get('cet1_req'))}; "
                       f"net charge-off rate {_pct(c.get('nco_rate_last'))} vs peer median {_pct(c.get('nco_median'))}",
               "insurer": f"book value per share growth {_pct(c.get('bvps_cagr'))} a year; average return on equity "
                          f"{_pct(c.get('roe_avg'))}; combined ratio {_pct(c.get('combined_ratio_avg'))}"}[t]
        miss = c.get("fq_missing") or []
        lines.append(f"- financials: {fq} ({t} table, {c.get('fq_years')} fiscal years). {det}."
                     + (f" Caveats: {', '.join(miss)}." if len(miss) else ""))
    vs = c.get("val_score")
    if vs is None or pd.isna(vs):
        lines.append(f"- valuation: NOT SCORED (missing: {', '.join(c.get('val_missing') or [])})")
    else:
        name = {"p_fcf": "price / free cash flow", "p_s": "price / sales", "p_tbv": "price / tangible book",
                "p_b": "price / book"}[c["val_metric"]]
        s = (f"- valuation: {int(vs)}. Current {name} {c['val_current']:.1f}, at the {c['val_pct'] * 100:.0f}th percentile of "
             f"{c.get('val_basis')} ({c.get('val_years')} years of history), base score {int(c['val_base'])}")
        if c.get("val_adj"):
            s += (f"; adjusted {int(c['val_adj']):+d} because free cash flow yield {_pct(c.get('fcf_yield'))} vs "
                  f"10-year Treasury {_pct(c.get('t10'))}")
        lines.append(s + f". Confidence {c.get('val_confidence')}.")
    if VL._ok(c.get("fcf_yield")) and VL._ok(c.get("t10")):
        rel = "below" if c["fcf_yield"] < c["t10"] else "above"
        lines.append(f"- Free cash flow yield [fcf_yield] {_pct(c['fcf_yield'])}, {rel} the 10-year Treasury yield "
                     f"[treasury_10y] {c['t10'] * 100:.2f}%.")
    neg = c.get("fq_negative_equity_years")
    if isinstance(neg, (list, tuple)) and len(neg):
        excl = c.get("fq_roe_excluded_years")
        lines.append(f"- Shareholders' equity was negative in fiscal {', '.join(map(str, neg))}; return on equity for "
                     f"{', '.join(map(str, excl if excl is not None else []))} is left out of the average. "
                     "Consider this history under risk.")
    return "\n".join(lines)


RAW_K = 1  # raw-text passages added per lens when its best card is not close enough
# Fingerprint of Jack's raw-text DB: chunk count + a hash of the chunk ids (no text). Part of the stored
# kb_version. Update it when the raw DB is rebuilt (a mismatch with the local DB stops scoring).
RAW_FINGERPRINT = "raw32761-fdd509"


@lru_cache(maxsize=1)
def raw_db() -> bool:
    """True when the raw-text DB is here and matches RAW_FINGERPRINT. Without it, scoring stops, except
    where KB_RAW_OPTIONAL=1 (GitHub Actions, which never gets the copyrighted DB): there scoring goes on
    while every card is within the threshold, i.e. while the full route would add no raw passage and
    the prompt is exactly the same; cards_for stops as soon as one slot would need a raw passage."""
    import os
    import retrieve as R  # kb_pipeline, on sys.path via src.kb
    import config as C
    if R.raw_available():
        ids = R._col(C.RAW_COLLECTION).get(include=[])["ids"]
        fp = f"raw{len(ids)}-" + hashlib.sha1("\n".join(sorted(ids)).encode()).hexdigest()[:6]
        if fp != RAW_FINGERPRINT:
            raise RuntimeError(f"raw-text DB at {C.CHROMA_DIR} is {fp}, expected {RAW_FINGERPRINT}: "
                               "update RAW_FINGERPRINT in src/agents/lens.py if the DB was rebuilt on purpose")
        return True
    if os.environ.get("KB_RAW_OPTIONAL") == "1":
        return False
    raise RuntimeError(f"raw-text vector DB not found at {C.CHROMA_DIR} (set KB_CHROMA_DIR)")


def kb_version() -> str:
    raw_db()
    return f"{KB_VERSION}+{RAW_FINGERPRINT}"


def raw_for(query: str, lens: str, date: str) -> list[dict]:
    """Jack's route: when no card is close enough (distance > config.CARD_DISTANCE_THRESHOLD, 0.52),
    add the investor's own primary-source passages, published on or before the scoring date."""
    import retrieve as R
    out = []
    for r in R.search_raw(query, person=R.LENS_PERSON[lens], k=RAW_K, before_date=date):
        m = r["meta"]
        out.append({"card_id": "rw-" + hashlib.sha1(r["id"].encode()).hexdigest()[:8], "kind": "raw", "lens": lens,
                    "person": m.get("person"), "chunk_id": r["id"], "title": m.get("title"), "date": m.get("date_iso"),
                    "url": m.get("url") or None, "text": r["text"].strip(), "distance": r["distance"]})
    return out


def cards_for(row: dict, date: str) -> dict:
    """Per qualitative subscore: one card per lens (Jack: per_person=1), point-in-time on date, and,
    when that lens's best card is further than the threshold, its investor's raw-text passage.
    Query = the company's data-driven traits + what the subscore asks. Jack's cards name the person
    in Chinese and a lens may be backfilled (e.g. Graham for Buffett), so each item is tagged by lens."""
    import config as C
    base = query_for(row)
    out = {}
    for sub in QUAL:
        q = f"{base}; {SUB_FOCUS[sub]}"
        got = search_kb(q, applies_to=sub, per_person=1, before_date=date)
        for c, lens in zip(got, INVESTORS):  # per_person returns buffett, munger, duan in that order
            c["lens"] = lens
        have = {c["lens"]: c.get("distance", 1.0) for c in got}
        for lens in INVESTORS:
            if have.get(lens, 1.0) > C.CARD_DISTANCE_THRESHOLD:
                if not raw_db():
                    raise RuntimeError(f"{row.get('ticker', '?')} {sub} ({lens} lens): no card within "
                                       f"{C.CARD_DISTANCE_THRESHOLD}, and the raw-text DB is not available here")
                got += raw_for(q, lens, date)
        out[sub] = got
    return out


def cards_block(cards: dict) -> str:
    has_raw = any(c.get("kind") == "raw" for cs in cards.values() for c in cs)
    # Without raw passages the header is unchanged, so earlier prompts (and their cached results) stay identical.
    lines = ["Principle cards from the knowledge base (cite by card_id; a quote may be used only word for word as given, with its source):"
             if not has_raw else
             "Principle cards from the knowledge base, plus source passages (the investor's own words, with "
             "their date) where no card was close enough. Cite either by its id in brackets, as you would a "
             "card_id; prefer a card when both fit; a quote may be used only word for word as given, with its source:"]
    for sub, cs in cards.items():
        lines.append(f"For {sub}:")
        for c in cs:
            if c.get("kind") == "raw":
                lines.append(f"- [{c['card_id']}] ({c['lens']} lens) passage from {c['person']}, "
                             f"\"{c['title']}\" ({c['date']}): {c['text']}")
                continue
            lines.append(f"- [{c['card_id']}] ({c['lens']} lens) {c['person']}: {c['principle']}. {c['explanation']}"
                         + (f" Quote: \"{c['quote']}\"" if c.get("quote") else "")
                         + (f" Source: {c['source']}." if c.get("source") else ""))
    return "\n".join(lines)


def context(date: str) -> dict:
    """Everything loaded once per run: value_lens inputs, valuation history, filings, insider trades, news."""
    inp, hist = VL.Inputs(), pd.read_parquet(VL.HIST)
    ins = pd.read_parquet(MG.INSIDERS) if MG.INSIDERS.exists() else None
    news = read("news")[["ticker", "date", "published_at", "headline", "publisher"]]
    return {"inp": inp, "hist": hist, "fl": read("filings"), "ft": read("filing_texts"), "ins": ins, "news": news,
            "code": VL.scores_at(date, inp, hist)}


def prepare(ticker: str, date: str, ctx: dict, features=None, seg=None) -> dict:
    model = model_name()
    row = feature_row(ticker, date, features)
    code = ctx["code"]
    c = code[code["ticker"] == ticker].iloc[0].to_dict()
    mg = MG.render_management(MG.facts(ticker, date, ctx["inp"], ctx["hist"], ctx["fl"], ctx["ins"]))
    prof = PR.profile(ticker, date, seg)
    cards = cards_for(row, date)
    data = "\n".join(x for x in render(row, blind=False).splitlines() if not x.startswith("Company:"))
    user = "\n\n".join([f"As-of date: {date}.", PR.render_profile(prof), data,
                        mg, code_block(c), cards_block(cards), RE.render_events(ticker, date, ctx["news"], ctx["fl"], ctx.get("ft")),
                        "Produce the JSON."])
    key = hashlib.sha256(f"{model}\n{SYSTEM}\n{user}".encode()).hexdigest()[:24]
    base = {"ticker": ticker, "date": date, "model": model, "kb_version": kb_version(), "prompt_key": key}
    return {"base": base, "user": user, "code": c, "cards": cards, "cpath": CACHE / f"lens_{key}.json"}


# ---------- weights and vetoes (code, not model) ----------

def lens_scores(sub: dict, incentive_issue: bool) -> dict:
    """sub: subscore -> int or None. Missing subscores drop out and the remaining weights are rescaled."""
    out = {}
    for inv, w in WEIGHTS.items():
        vetoes, blocked = [], None
        if inv == "buffett":
            if sub["management"] is not None and sub["management"] <= 1:
                blocked = "Integrity concerns about management: outside the framework."
            if sub["valuation"] is not None and sub["valuation"] <= 2:
                vetoes.append("Possibly a good business, but no margin of safety at today's price.")
        elif inv == "munger":
            if sub["understandability"] is not None and sub["understandability"] <= 2:
                blocked = "Outside the circle of competence."
            if incentive_issue:
                vetoes.append("Incentive problems flagged.")
        else:
            if sub["understandability"] is not None and sub["understandability"] <= 2:
                blocked = "Don't understand it, don't invest (不懂不做)."
            elif sub["management"] is not None and sub["management"] <= 2:
                blocked = "Culture does not fit benfen (本分)."
        have = {k: v for k, v in sub.items() if v is not None}
        wsum = sum(w[k] for k in have)
        score = None if blocked or wsum == 0 else round(sum(w[k] * v for k, v in have.items()) / wsum, 1)
        out[inv] = {"score": score, "vetoes": ([blocked] if blocked else []) + vetoes,
                    "partial": sorted(set(SUBSCORES) - set(have))}
    return out


def assemble(p: dict, m: dict) -> dict:
    """Model JSON + code scores -> the value_lens.md section 6 object."""
    c = p["code"]
    valid = {x["card_id"] for cs in p["cards"].values() for x in cs}
    keep = lambda ids: [i for i in ids if i in valid]  # noqa: E731  drop ids the model made up
    fq = None if c.get("fq_score") is None or pd.isna(c.get("fq_score")) else int(c["fq_score"])
    vs = None if c.get("val_score") is None or pd.isna(c.get("val_score")) else int(c["val_score"])
    subs = {k: {**m[k], "cards": keep(m[k]["cards"])} for k in QUAL}
    subs["financials"] = {"score": fq, "scored_by": "code", "explanation": m["financials_explanation"]}
    subs["valuation"] = {"score": vs, "scored_by": "code", "explanation": m["valuation_explanation"]}
    missing = list(m["missing_inputs"]) + [f"{k}: {', '.join(c.get(f'{x}_missing') or [])}"
                                           for k, x, s in (("financials", "fq", fq), ("valuation", "val", vs)) if s is None]
    ls = lens_scores({k: subs[k]["score"] for k in SUBSCORES}, bool(m["risk"]["incentive_issue"]))
    own = {i: {x["card_id"] for cs in p["cards"].values() for x in cs if x.get("lens") == i} for i in INVESTORS}
    lenses = {i: {**ls[i], "conclusion": m["lenses"][i]["conclusion"], "cards": keep(m["lenses"][i]["cards"]),
                  "cites_own_card": bool(own[i] & set(m["lenses"][i]["cards"]))} for i in INVESTORS}
    return {"ticker": p["base"]["ticker"], "as_of": p["base"]["date"], "missing_inputs": missing,
            "subscores": {k: subs[k] for k in SUBSCORES}, "lenses": lenses, "comparison": m["comparison"],
            "disclaimer": DISCLAIMER}


def checks(out: dict) -> list[str]:
    """Section 7 self-check, done by code on the assembled object."""
    bad = []
    for k in QUAL:
        if not out["subscores"][k]["cards"]:
            bad.append(f"{k}: no valid card")
    for i in INVESTORS:
        if not out["lenses"][i].get("cites_own_card"):
            bad.append(f"{i}: conclusion cites no {i} card")
    text = json.dumps(out, ensure_ascii=False).lower()
    # recommendation language only ("sell power" is fine, "sell the stock" is not)
    pats = (r"\b(buffett|munger|duan)\s+(thinks|believes|would buy|would sell)", r"\btarget price\b",
            r"\bprice target\b", r"\b(buy|sell|hold|accumulate)\s+(the\s+)?(stock|shares)\b",
            r"\b(a|strong)\s+(buy|sell)\b", r"\brecommend(ed|s)?\s+(buying|selling|holding)\b")
    for pat in pats:
        m = re.search(pat, text)
        if m:
            bad.append(f"forbidden wording: {m.group(0)}")
    return bad


def to_row(out: dict, base: dict) -> dict:
    s, l = out["subscores"], out["lenses"]
    return {**base, **{f"{k}_score": s[k]["score"] for k in SUBSCORES},
            **{f"{i}_score": l[i]["score"] for i in INVESTORS},
            **{f"{i}_vetoes": json.dumps(l[i]["vetoes"], ensure_ascii=False) for i in INVESTORS},
            "incentive_issue": s["risk"]["incentive_issue"], "checks": json.dumps(checks(out)),
            "result": json.dumps(out, ensure_ascii=False), "abstained": False}


def finish(p: dict, resp=None, error: str | None = None) -> dict:
    rec = {"model": p["base"]["model"], "user": p["user"], "called_at": datetime.now(timezone.utc).isoformat()}
    try:
        if error:
            raise RuntimeError(error)
        rec["usage"] = resp.usage.to_dict()
        if resp.stop_reason == "refusal":
            raise ValueError(f"refusal: {resp.stop_details}")
        rec["response"] = next(b.text for b in resp.content if b.type == "text")
        rec["parsed"] = json.loads(rec["response"])
        row = to_row(assemble(p, rec["parsed"]), p["base"])
    except Exception as e:  # noqa: BLE001  abstain, never a silent neutral
        rec["error"] = f"{type(e).__name__}: {e}"
        row = {**p["base"], "abstained": True, "checks": json.dumps([rec["error"]])}
    CACHE.mkdir(parents=True, exist_ok=True)
    p["cpath"].write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
    return row


def request_params(model: str, user: str) -> dict:
    return dict(model=model, max_tokens=16000,
                system=[{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": user}],
                output_config={"effort": "low", "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA}})


def score(ticker: str, date: str, ctx: dict, client=None, features=None, seg=None, rep: int = 0) -> dict:
    """rep > 0: an independent repeat of the same prompt (noise test), cached apart, never saved."""
    p = prepare(ticker, date, ctx, features, seg)
    if rep:
        p["cpath"] = p["cpath"].with_name(p["cpath"].stem + f"_r{rep}.json")
        p["base"] = {**p["base"], "rep": rep}
    if p["cpath"].exists():
        rec = json.loads(p["cpath"].read_text(encoding="utf-8"))
        if "parsed" in rec:
            return to_row(assemble(p, rec["parsed"]), p["base"])
    try:
        client = client or anthropic.Anthropic()
        kw = request_params(p["base"]["model"], p["user"])
        resp = client.messages.create(**kw)
    except Exception as e:  # noqa: BLE001
        return finish(p, error=f"{type(e).__name__}: {e}")
    return finish(p, resp)


RUNS = 3  # independent runs per company and date; subscores are averaged (docs/tier_display_proposal.md)


def _cached(p: dict, rep: int) -> dict:
    """The prepared call for run `rep` (0 = the original cache file), with its cached result if any."""
    q = dict(p)
    if rep:
        q["cpath"] = p["cpath"].with_name(p["cpath"].stem + f"_r{rep}.json")
    q["rec"] = json.loads(q["cpath"].read_text(encoding="utf-8")) if q["cpath"].exists() else None
    return q


def combine(p: dict, outs: list[dict]) -> dict:
    """Several assembled runs of one prompt -> one row: mean subscores, lens scores and vetoes recomputed
    from the means, text from the run whose lens scores are closest to the combined ones."""
    sub = {}
    for k in SUBSCORES:
        v = [o["subscores"][k]["score"] for o in outs if o["subscores"][k]["score"] is not None]
        sub[k] = round(sum(v) / len(v), 2) if v else None
    incentive = sum(bool(o["subscores"]["risk"]["incentive_issue"]) for o in outs) * 2 > len(outs)  # majority
    ls = lens_scores(sub, incentive)

    def dist(o):
        return sum(abs((o["lenses"][i]["score"] if o["lenses"][i]["score"] is not None else 0)
                       - (ls[i]["score"] if ls[i]["score"] is not None else 0)) for i in INVESTORS)
    rep = min(outs, key=dist)
    out = json.loads(json.dumps(rep, ensure_ascii=False))
    for k in SUBSCORES:
        out["subscores"][k]["score"] = sub[k]
    out["subscores"]["risk"]["incentive_issue"] = incentive
    for i in INVESTORS:
        out["lenses"][i].update({k: ls[i][k] for k in ("score", "vetoes", "partial")})
        got = [o["lenses"][i]["score"] for o in outs if o["lenses"][i]["score"] is not None]
        out["lenses"][i]["spread"] = round(max(got) - min(got), 2) if len(got) > 1 else None
    out["runs"] = len(outs)
    row = to_row(out, p["base"])
    row.update({"runs": len(outs), **{f"{i}_spread": out["lenses"][i]["spread"] for i in INVESTORS}})
    return row


def score_many(tickers, date: str, ctx: dict, runs: int = RUNS, features=None, seg=None,
               workers: int = 6, client=None) -> list[dict]:
    """Score companies `runs` times each (cached runs are reused) and combine them.
    Retrieval and prompt building run one company at a time; model calls run in parallel threads."""
    from concurrent.futures import ThreadPoolExecutor
    preps = {t: prepare(t, date, ctx, features, seg) for t in tickers}
    calls = {(t, r): _cached(p, r) for t, p in preps.items() for r in range(runs)}
    todo = [k for k, q in calls.items() if not (q["rec"] and "parsed" in q["rec"])]
    if todo:
        client = client or anthropic.Anthropic()

        def call(k):
            q = calls[k]
            try:
                resp = client.messages.create(**request_params(q["base"]["model"], q["user"]))
            except Exception as e:  # noqa: BLE001
                finish(q, error=f"{type(e).__name__}: {e}")
                return
            finish(q, resp)
        with ThreadPoolExecutor(workers) as ex:
            list(ex.map(call, todo))
    rows = []
    for t, p in preps.items():
        outs = []
        for r in range(runs):
            q = _cached(p, r)
            if q["rec"] and "parsed" in q["rec"]:
                try:
                    outs.append(assemble(p, q["rec"]["parsed"]))
                except Exception:  # noqa: BLE001  a malformed run is left out of the mean
                    pass
        if outs:
            rows.append(combine(p, outs))
        else:
            rows.append({**p["base"], "abstained": True, "checks": json.dumps(["no valid run"]), "runs": 0})
    print(f"   {date}: {len(todo)} new model calls, {sum(r['abstained'] for r in rows)} abstained", flush=True)
    return rows


def save(rows: list[dict]) -> int:
    new = pd.DataFrame([r for r in rows if not r["abstained"]])
    if new.empty:
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    old = pd.read_parquet(OUT) if OUT.exists() else pd.DataFrame()
    allr = pd.concat([old, new], ignore_index=True).drop_duplicates(["ticker", "date", "model", "kb_version"], keep="last")
    allr.to_parquet(OUT, index=False)
    return len(new)


if __name__ == "__main__":
    cmd, date = sys.argv[1], None
    if cmd == "show":
        t, date = sys.argv[2], sys.argv[3]
        p = prepare(t, date, context(date))
        print("=== SYSTEM ===\n" + SYSTEM + "\n\n=== USER ===\n" + p["user"])
        print(f"\n[chars: system {len(SYSTEM)}, user {len(p['user'])}]")
    elif cmd == "run":
        date, tickers = sys.argv[2], sys.argv[3:]
        ctx = context(date)
        rows = [score(t, date, ctx) for t in tickers]
        print(f"saved {save(rows)} rows")
        for r in rows:
            print({k: r.get(k) for k in ("ticker", "moat_score", "management_score", "financials_score", "valuation_score",
                                         "risk_score", "understandability_score", "buffett_score", "munger_score",
                                         "duan_score", "buffett_vetoes", "munger_vetoes", "duan_vetoes", "checks")})
