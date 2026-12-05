"""score(ticker, date, investor) -> Signal row (the ME -> PM contract).

Failure contract (adapted from virattt/ai-hedge-fund, MIT, Copyright (c) 2024 Virat Singh):
- data problems raise (a broken snapshot must never silently become a neutral view);
- LLM call / parse / refusal failures ABSTAIN: score 0, abstained=True, reason kept;
- every prompt + response is cached by hash, so an unchanged input never pays twice
  and every score can be audited later.
"""
import hashlib
import json
from datetime import datetime, timezone

import anthropic
import pandas as pd

from src.agents.personas import system_prompt
from src.agents.render import principles_block, query_for, render
from src.common.config import DATA, env
from src.common.store import append

try:  # Jack's real retrieval when it exists, the stub otherwise
    from src.kb.search import search_kb
except ImportError:
    from src.agents.kb_stub import search_kb

CACHE = DATA / "derived" / "llm_cache"
FEATURES = DATA / "derived" / "features.parquet"
DEFAULT_MODEL = "claude-opus-5-5"
FALLBACK_OK = {"claude-opus-5-5", "claude-sonnet-5-5"}  # server-side refusal fallback
STANCE = {"bullish": 1, "neutral": 0, "bearish": -1}

OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "stance": {"type": "string", "enum": ["bullish", "neutral", "bearish"]},
        "confidence": {"type": "integer"},
        "reasoning": {"type": "string"},
        "key_points": {"type": "array", "items": {"type": "string"}},
        "risks": {"type": "array", "items": {"type": "string"}},
        "cited_chunk_ids": {"type": "array", "items": {"type": "string"}},
        "cited_data_fields": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["stance", "confidence", "reasoning", "key_points", "risks", "cited_chunk_ids",
                 "cited_data_fields"],
    "additionalProperties": False,
}
INSTRUCTIONS = ("Judge this company through your principles. reasoning: 3-5 sentences in your voice. "
                "key_points: up to 3 short strengths; risks: up to 3 short risks. confidence: integer 0-100.")


def model_name() -> str:
    return env("ANTHROPIC_MODEL") or DEFAULT_MODEL


def feature_row(ticker: str, date: str) -> dict:
    if not FEATURES.exists():
        raise RuntimeError("features.parquet missing: run python -m src.features.build")
    f = pd.read_parquet(FEATURES)
    hit = f[(f["ticker"] == ticker) & (f["date"] == date)]
    if hit.empty:
        from src.features.build import build
        hit = build([pd.Timestamp(date)])
        hit = hit[hit["ticker"] == ticker]
    return hit.iloc[0].to_dict()


def build_prompt(ticker: str, date: str, investor: str, blind: bool) -> tuple[str, str, list[dict]]:
    row = feature_row(ticker, date)
    chunks = search_kb(investor, query_for(row), k=6, before_date=date)
    user = f"{render(row, blind)}\n\n{principles_block(chunks)}\n\n{INSTRUCTIONS}"
    return system_prompt(investor), user, chunks


def request_params(model: str, system: str, user: str) -> dict:
    """Shared by live calls and the Batches API (L11)."""
    return dict(model=model, max_tokens=4000,
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": user}],
                output_config={"effort": "low", "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA}})


def _call(client: anthropic.Anthropic, model: str, system: str, user: str):
    kw = request_params(model, system, user)
    if model in FALLBACK_OK:
        return client.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kw)
    return client.messages.create(**kw)


def parse_output(text: str) -> dict:
    parsed = json.loads(text)
    if parsed["stance"] not in STANCE or not 0 <= int(parsed["confidence"]) <= 100:
        raise ValueError(f"invalid output: {parsed}")
    return parsed


def abstain(base: dict, reason: str) -> dict:
    return {**base, "stance": "abstain", "score": 0, "confidence": 0.0, "reasoning": f"abstained: {reason}",
            "key_points": "[]", "risks": "[]", "cited_chunk_ids": "[]", "cited_data_fields": "[]",
            "abstained": True}


def score(ticker: str, date: str, investor: str, blind: bool = False, client=None) -> dict:
    model = model_name()
    system, user, chunks = build_prompt(ticker, date, investor, blind)
    key = hashlib.sha256(f"{model}\n{system}\n{user}".encode()).hexdigest()[:24]
    base = {"ticker": ticker, "date": date, "investor": investor, "model": model,
            "mode": "blind" if blind else "live", "prompt_key": key,
            "source": "claude_scoring", "as_of": date}
    CACHE.mkdir(parents=True, exist_ok=True)
    cpath = CACHE / f"{key}.json"
    if cpath.exists():
        rec = json.loads(cpath.read_text(encoding="utf-8"))
        if "parsed" in rec:
            return to_signal(base, rec["parsed"], chunks)
    rec = {"model": model, "system": system, "user": user,
           "called_at": datetime.now(timezone.utc).isoformat()}
    try:
        resp = _call(client or anthropic.Anthropic(), model, system, user)
        rec["usage"] = resp.usage.to_dict()
        if resp.stop_reason == "refusal":
            raise ValueError(f"refusal: {resp.stop_details}")
        text = next(b.text for b in resp.content if b.type == "text")
        rec["response"] = text
        parsed = parse_output(text)
    except Exception as e:  # noqa: BLE001  -> abstain, never a silent neutral
        rec["error"] = f"{type(e).__name__}: {e}"
        cpath.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
        return abstain(base, rec["error"])
    rec["parsed"] = parsed
    cpath.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
    return to_signal(base, parsed, chunks)


def to_signal(base: dict, p: dict, chunks: list[dict]) -> dict:
    valid = {c["id"] for c in chunks}
    cited = [c for c in p["cited_chunk_ids"] if c in valid]  # drop ids the model made up
    conf = int(p["confidence"])
    return {**base, "stance": p["stance"], "score": STANCE[p["stance"]] * conf, "confidence": conf / 100,
            "reasoning": p["reasoning"], "key_points": json.dumps(p["key_points"][:3], ensure_ascii=False),
            "risks": json.dumps(p["risks"][:3], ensure_ascii=False), "cited_chunk_ids": json.dumps(cited),
            "cited_data_fields": json.dumps(p["cited_data_fields"]), "abstained": False}


def save(signals: list[dict], keep_abstain: bool = False) -> dict:
    """Abstains are not stored by default: the key is first-wins, so a transient API failure
    (billing, rate limit, outage) would otherwise block the real score from ever being saved.
    The failure itself stays auditable in the llm_cache record."""
    rows = [s for s in signals if keep_abstain or not s["abstained"]]
    if not rows:
        return {"table": "scores", "new_rows": 0, "skipped_abstain": len(signals)}
    res = append("scores", pd.DataFrame(rows))
    res["skipped_abstain"] = len(signals) - len(rows)
    return res
