"""score(ticker, date, investor) -> Signal row (the ME -> PM contract).

Failure contract (adapted from virattt/ai-hedge-fund, MIT, Copyright (c) 2024 Virat Singh):
- data problems raise (a broken snapshot must never silently become a neutral view);
- LLM call / parse / refusal failures ABSTAIN: score 0, abstained=True, reason kept;
- every prompt + response is cached by hash, so an unchanged input never pays twice
  and every score can be audited later.
Live calls (score) and the Batches API (src.agents.history) share prepare() / finish().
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
    from src.kb import search as _kb
except ImportError:
    from src.agents import kb_stub as _kb
search_kb = _kb.search_kb
# which knowledge base produced the principles; part of the scores key, so stub and RAG runs coexist
KB_VERSION = getattr(_kb, "KB_VERSION", "stub" if _kb.__name__.endswith("kb_stub") else "unversioned")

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


def prompt_version() -> str:
    """Hash of everything fixed in the prompt (personas, rules, instructions, schema)."""
    fixed = "\n".join(system_prompt(i) for i in ("buffett", "munger", "duan")) + INSTRUCTIONS + json.dumps(OUTPUT_SCHEMA)
    return hashlib.sha256(fixed.encode()).hexdigest()[:12]


def feature_row(ticker: str, date: str, features: pd.DataFrame | None = None) -> dict:
    """features given (a frozen snapshot) -> strict lookup, never rebuilt."""
    if features is not None:
        hit = features[(features["ticker"] == ticker) & (features["date"] == date)]
        if hit.empty:
            raise KeyError(f"{ticker} {date} not in frozen features")
        return hit.iloc[0].to_dict()
    if not FEATURES.exists():
        raise RuntimeError("features.parquet missing: run python -m src.features.build")
    f = pd.read_parquet(FEATURES)
    hit = f[(f["ticker"] == ticker) & (f["date"] == date)]
    if hit.empty:
        from src.features.build import build
        hit = build([pd.Timestamp(date)])
        hit = hit[hit["ticker"] == ticker]
    return hit.iloc[0].to_dict()


def request_params(model: str, system: str, user: str) -> dict:
    return dict(model=model, max_tokens=4000,
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": user}],
                output_config={"effort": "low", "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA}})


def prepare(ticker: str, date: str, investor: str, blind: bool = False, features=None, rep: int = 0) -> dict:
    """Everything needed to call the model; rep>0 = an independent repeat (noise test), cached apart."""
    model = model_name()
    row = feature_row(ticker, date, features)
    chunks = search_kb(investor, query_for(row), k=6, before_date=date)
    system, user = system_prompt(investor), f"{render(row, blind)}\n\n{principles_block(chunks)}\n\n{INSTRUCTIONS}"
    key = hashlib.sha256(f"{model}\n{system}\n{user}".encode()).hexdigest()[:24]
    ckey = key if rep == 0 else f"{key}_r{rep}"
    base = {"ticker": ticker, "date": date, "investor": investor, "model": model, "mode": "blind" if blind else "live",
            "kb_version": KB_VERSION, "prompt_key": key, "source": "claude_scoring", "as_of": date}
    return {"base": base, "system": system, "user": user, "chunks": chunks, "cpath": CACHE / f"{ckey}.json"}


def cached(p: dict) -> dict | None:
    if p["cpath"].exists():
        rec = json.loads(p["cpath"].read_text(encoding="utf-8"))
        if "parsed" in rec:
            return to_signal(p["base"], rec["parsed"], p["chunks"])
    return None


def finish(p: dict, resp=None, error: str | None = None) -> dict:
    """Turn a model response (or an error) into a Signal row and write the cache record."""
    rec = {"model": p["base"]["model"], "system": p["system"], "user": p["user"],
           "called_at": datetime.now(timezone.utc).isoformat()}
    try:
        if error:
            raise RuntimeError(error)
        rec["usage"] = resp.usage.to_dict()
        if resp.stop_reason == "refusal":
            raise ValueError(f"refusal: {resp.stop_details}")
        text = next(b.text for b in resp.content if b.type == "text")
        rec["response"] = text
        parsed = parse_output(text)
    except Exception as e:  # noqa: BLE001  -> abstain, never a silent neutral
        rec["error"] = f"{type(e).__name__}: {e}"
        CACHE.mkdir(parents=True, exist_ok=True)
        p["cpath"].write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
        return abstain(p["base"], rec["error"])
    rec["parsed"] = parsed
    CACHE.mkdir(parents=True, exist_ok=True)
    p["cpath"].write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
    return to_signal(p["base"], parsed, p["chunks"])


def _call(client: anthropic.Anthropic, model: str, system: str, user: str):
    kw = request_params(model, system, user)
    if model in FALLBACK_OK:
        return client.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kw)
    return client.messages.create(**kw)


def score(ticker: str, date: str, investor: str, blind: bool = False, client=None, features=None,
          rep: int = 0) -> dict:
    p = prepare(ticker, date, investor, blind, features, rep)
    hit = cached(p)
    if hit:
        return hit
    try:
        resp = _call(client or anthropic.Anthropic(), p["base"]["model"], p["system"], p["user"])
    except Exception as e:  # noqa: BLE001
        return finish(p, error=f"{type(e).__name__}: {e}")
    return finish(p, resp)


def parse_output(text: str) -> dict:
    parsed = json.loads(text)
    if parsed["stance"] not in STANCE or not 0 <= int(parsed["confidence"]) <= 100:
        raise ValueError(f"invalid output: {parsed}")
    return parsed


def abstain(base: dict, reason: str) -> dict:
    return {**base, "stance": "abstain", "score": 0, "confidence": 0.0, "reasoning": f"abstained: {reason}",
            "key_points": "[]", "risks": "[]", "cited_chunk_ids": "[]", "cited_data_fields": "[]",
            "abstained": True}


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
