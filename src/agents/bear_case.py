"""Case against: for each company that fits at least one lens, a sceptic's strongest case that the
"fits" verdict is wrong or fragile (in the spirit of the bull/bear debate in TradingAgents,
arXiv:2412.20138; our own prompt and code).

python -m src.agents.bear_case 2026-12-04     billed: one call per company in a "fit" tier (~$0.003 each)

Display only: it never changes a score or a tier. The model sees exactly the scoring input plus the
scored result, and must use only figures and events from that input (checked: numbers not found in
the input and forbidden wording are listed in `checks`). Cached by prompt hash, so a re-run is free.
Output: data/derived/value_lens/bear_cases.parquet (one row per ticker and date).
"""
import hashlib
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import anthropic
import pandas as pd

from src.agents import lens as L
from src.agents import tiers as T
from src.eval.audit_lens import unknown_numbers

OUT = L.OUT.parent / "bear_cases.parquet"

SYSTEM = """You are the sceptical partner on an investment committee. A colleague has analysed one
company through the publicly stated investment frameworks of Warren Buffett, Charlie Munger and Duan
Yongping, and the company fits at least one of them. Your job is to make the strongest honest case
that the "fits" verdict is wrong or fragile.

Rules:
- Use only the figures and events in the input. Write numbers exactly as they appear there; do not
  compute new figures and do not add facts from memory. Treat the as-of date as today.
- Give 2 or 3 points. Each names the subscore it challenges (moat, management, financials, valuation,
  risk or understandability) and the evidence in the input. Prefer what the colleague's write-up
  underweights; do not just repeat its own risk paths unless you take them further.
- News headlines are press reports, not facts; say so when you rely on one.
- If the case against is weak, say so plainly and rate severity low. Do not invent problems.
- No buy, sell, hold or price-target language and no short-term price calls. Write "under Buffett's
  framework", never "Buffett thinks"."""

POINT = {"type": "object", "properties": {
    "claim": {"type": "string"}, "evidence": {"type": "string"},
    "challenges": {"type": "string", "enum": list(L.SUBSCORES)},
    "severity": {"type": "string", "enum": ["low", "medium", "high"]}},
    "required": ["claim", "evidence", "challenges", "severity"], "additionalProperties": False}
SCHEMA = {"type": "object", "properties": {
    "points": {"type": "array", "items": POINT},
    "what_would_change": {"type": "string"},
    "overall": {"type": "string"}},
    "required": ["points", "what_would_change", "overall"], "additionalProperties": False}


def colleague(res: dict, fit: list[str]) -> str:
    """The scored result, compact: what the sceptic argues against."""
    s, ln = res["subscores"], res["lenses"]
    out = {"fits under": fit,
           "lens scores": {i: ln[i]["score"] for i in L.INVESTORS},
           "subscores": {k: {"score": s[k]["score"], "evidence": s[k].get("evidence") or s[k].get("explanation")}
                         for k in L.SUBSCORES},
           "risk paths": [x["path"] for x in s["risk"].get("failure_paths", [])],
           "conclusions": {i: ln[i]["conclusion"] for i in fit}}
    return json.dumps(out, ensure_ascii=False, indent=1)


def checks(b: dict, user: str) -> list[str]:
    texts = [(f"point{i}", f"{x['claim']} {x['evidence']}") for i, x in enumerate(b["points"])]
    texts += [("what_would_change", b["what_would_change"]), ("overall", b["overall"])]
    bad = [f"number not in input: {x}" for x in unknown_numbers(texts, user)]
    text = " ".join(t for _, t in texts)
    pats = (r"\b(buffett|munger|duan)\s+(thinks|believes|would buy|would sell)", r"\bprice target\b",
            r"\b(buy|sell|hold|accumulate)\s+(the\s+)?(stock|shares)\b", r"\b(a|strong)\s+(buy|sell)\b")
    for pat in pats:
        m = re.search(pat, text.lower())
        if m:
            bad.append(f"forbidden wording: {m.group(0)}")
    return bad


def fit_today(date: str) -> dict[str, list[str]]:
    s = pd.read_parquet(L.OUT)
    s = s[(s["date"] <= date) & s["kb_version"].str.startswith("kb-") & ~s["abstained"].astype(bool)]
    h = T.history(s.drop_duplicates(["ticker", "date"], keep="last"))
    h = h[(h["date"] == date) & (h["tier"] == "fit")]
    return {t: sorted(g["investor"]) for t, g in h.groupby("ticker")}


def run(date: str, workers: int = 6, client=None) -> str:
    fit = fit_today(date)
    if not fit:
        return "no company in a fit tier"
    s = pd.read_parquet(L.OUT)
    s = s[s["date"] == date].drop_duplicates("ticker", keep="last").set_index("ticker")
    ctx = L.context(date)
    jobs = []
    for t, lenses in fit.items():
        p = L.prepare(t, date, ctx)
        user = p["user"] + "\n\nThe colleague's result to challenge:\n" + colleague(json.loads(s.loc[t, "result"]), lenses)
        key = hashlib.sha256(f"{p['base']['model']}\n{SYSTEM}\n{user}".encode()).hexdigest()[:24]
        jobs.append({"ticker": t, "fit": lenses, "user": user, "key": key, "model": p["base"]["model"],
                     "path": L.CACHE / f"bear_{key}.json"})

    def call(j):
        if j["path"].exists():
            rec = json.loads(j["path"].read_text(encoding="utf-8"))
            if "parsed" in rec:
                return rec
        rec = {"model": j["model"], "called_at": datetime.now(timezone.utc).isoformat()}
        try:
            resp = (client or anthropic.Anthropic()).messages.create(
                model=j["model"], max_tokens=4000,
                system=[{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": j["user"]}],
                output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}})
            rec["usage"] = resp.usage.to_dict()
            if resp.stop_reason == "refusal":
                raise ValueError("refusal")
            rec["parsed"] = json.loads(next(b.text for b in resp.content if b.type == "text"))
        except Exception as e:  # noqa: BLE001  no case against is shown rather than a broken one
            rec["error"] = f"{type(e).__name__}: {e}"
        L.CACHE.mkdir(parents=True, exist_ok=True)
        j["path"].write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
        return rec

    with ThreadPoolExecutor(workers) as ex:
        recs = list(ex.map(call, jobs))
    rows = []
    for j, rec in zip(jobs, recs):
        if "parsed" not in rec:
            continue
        b = rec["parsed"]
        text = json.dumps(b, ensure_ascii=False)
        rows.append({"ticker": j["ticker"], "date": date, "fits_under": json.dumps(j["fit"]),
                     "bear_case": text, "checks": json.dumps(checks(b, j["user"]), ensure_ascii=False),
                     "model": j["model"], "kb_version": L.KB_VERSION, "prompt_key": j["key"]})
    new = pd.DataFrame(rows)
    old = pd.read_parquet(OUT) if OUT.exists() else pd.DataFrame()
    if len(old):
        old = old[old["date"] != date]
    pd.concat([old, new], ignore_index=True).to_parquet(OUT, index=False)
    failed = len(jobs) - len(rows)
    return f"{len(rows)} cases against ({', '.join(new['ticker'])})" + (f", {failed} failed" if failed else "")


if __name__ == "__main__":
    print(run(sys.argv[1]))
