"""Ask the monitor: a chatbot that answers from our tables (SQL) and the investor knowledge base (RAG).

Needs ANTHROPIC_API_KEY in .env (or Streamlit secrets). Claude is used at inference only.
Tools:
  run_sql(query)                      one DuckDB SELECT over in-memory copies of the tables; file access is
                                      switched off and locked, so a query can't read .env or any other file
  search_kb(investor, query, k)       ME group's knowledge base (stub until it is merged)
Demo-safe (R8): the chatbot sees a derived `returns` view, never raw vendor prices, and news without summaries.
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from appdata import LABEL, NAMES, T, cards, footer, setup, stop_page  # noqa: E402

try:
    from dotenv import load_dotenv

    load_dotenv(T.ROOT / ".env")
except ImportError:
    pass

# separate from ANTHROPIC_MODEL, which lulu's scoring code uses
MODEL = os.getenv("CHAT_MODEL", "claude-sonnet-5-5")
MAX_TOKENS = 4000
# server-side refusal fallback (same models and beta as src/agents/score.py)
FALLBACK_OK = {"claude-opus-5-5", "claude-sonnet-5-5"}
MAX_ROWS = 200
MAX_TOOL_ROUNDS = 6

t = setup("Ask the monitor")
latest = T.score_dates(t)[-1]
scale = t.get("score_scale", "pm100")


def _api_key():
    key = os.getenv("ANTHROPIC_API_KEY")
    if not key:
        try:
            key = st.secrets.get("ANTHROPIC_API_KEY")
        except Exception:  # noqa: BLE001 - no secrets file
            key = None
    return key


# --- data access ---------------------------------------------------------------------
class ToolError(Exception):
    """A tool failed in a way the model can act on; sent back as tool_result with is_error=true."""


def chat_tables() -> dict:
    """What the chatbot may query. Demo-safe: a derived returns view instead of raw prices, news without summaries."""
    out = {}
    for name, df in t.items():
        if not isinstance(df, pd.DataFrame) or df.empty or name == "prices":
            continue
        out[name] = df.drop(columns=["summary"], errors="ignore") if name == "news" else df
    rets = T.returns_view(t.get("prices"))
    if rets is not None:
        out["returns"] = rets
    return out


@st.cache_resource
def duck():
    import duckdb

    con = duckdb.connect()
    for name, df in chat_tables().items():
        df = df.copy()
        for c in df.columns:  # list columns -> text so DuckDB can register them
            if df[c].dtype == object and df[c].map(lambda v: isinstance(v, (list, tuple)) or hasattr(v, "tolist")).any():
                df[c] = df[c].map(lambda v: ", ".join(T.as_list(v)))
        con.register(name, df)
    # The tables are in memory now: switch off every file / network access and lock the setting,
    # so no query can read .env or any other file (sniff_csv, parquet_scan, FROM 'path', ...).
    con.execute("SET enable_external_access = false")
    con.execute("SET lock_configuration = true")
    return con


def schema_text() -> str:
    return "\n".join(f"- {name} ({len(df)} rows): " + ", ".join(map(str, df.columns))
                     for name, df in chat_tables().items())


def check_single_select(q: str) -> None:
    """Exactly one statement, and it must be a SELECT (WITH ... SELECT included). DuckDB's own parser decides."""
    import duckdb

    try:
        stmts = duckdb.extract_statements(q)
    except Exception as exc:  # noqa: BLE001 - syntax error: let the model fix its query
        raise ToolError(f"SQL error: {exc}") from exc
    if len(stmts) != 1 or stmts[0].type != duckdb.StatementType.SELECT:
        raise ToolError("Refused: only a single SELECT (or WITH ... SELECT) statement is allowed.")


def run_sql(query: str) -> str:
    q = str(query).strip().rstrip(";").strip()
    check_single_select(q)
    try:
        df = duck().execute(q).fetchdf()
    except Exception as exc:  # noqa: BLE001
        raise ToolError(f"SQL error: {exc}") from exc
    note = f"\n(showing {MAX_ROWS} of {len(df)} rows)" if len(df) > MAX_ROWS else ""
    return df.head(MAX_ROWS).to_csv(index=False)[:12000] + note


def search_kb(investor: str, query: str, k: int = 5) -> str:
    """Investor knowledge base, best source available:
    1. src.kb.search.search_kb (the agreed interface lulu's scoring uses),
    2. src.kb.search_kb (Jack's vector DB; needs the local index built),
    3. keyword search over the committed card files (always works offline).
    """
    if investor not in NAMES:
        raise ToolError(f"Unknown investor '{investor}'; use one of {', '.join(NAMES)}.")
    k = max(1, min(int(k), 20))
    before = T.kb_before(investor, latest)  # Buffett <= 2025 rule for the Buffett lens
    chunks, used = None, ""
    try:
        from src.kb.search import search_kb as _s

        chunks, used = _s(investor, query, k=k, before_date=before), "src.kb.search"
    except Exception:  # noqa: BLE001 - not built / not merged
        try:
            from src.kb import search_kb as _j

            rows = _j(query, lens=investor, k=k, before_date=before)
            # the Buffett cutoff also applies per card AUTHOR: other lenses can be tagged on Buffett's cards
            rows = [r for r in rows if T.card_allowed(r.get("person"), r.get("date"), latest)]
            chunks = [{"id": r.get("card_id"), "investor": investor, "source_id": r.get("source"),
                       "date": r.get("date"), "type": "card", "url": r.get("url", ""),
                       "text": f"{r.get('quote', '')} | {r.get('principle', '')}"} for r in rows]
            used = "src.kb (vector DB)"
        except Exception:  # noqa: BLE001
            # scoring date only: keyword_cards applies the Buffett cutoff by card author
            chunks, used = T.keyword_cards(cards(), investor, query, k, latest), "keyword search over cards"
    out = [{key: (c.get(key) if isinstance(c, dict) else getattr(c, key, None))
            for key in ("id", "investor", "source_id", "date", "type", "url", "text")} for c in chunks or []]
    registry = cards()
    for c in out:  # public links only, whichever retrieval path answered (no Baidu shares / extraction codes)
        c["url"], c["source_id"] = T.card_link_fields(c.get("id"), c.get("url"), c.get("source_id"), registry)
    if not out:
        return f"No matching principles found ({used})."
    return json.dumps({"retrieval": used, "chunks": out}, ensure_ascii=False, default=str)[:12000]


TOOLS = [
    {
        "name": "run_sql",
        "description": "Run one DuckDB SELECT over the monitor's tables and get CSV back (max 200 rows). Tables and columns are listed in the system prompt.",
        "input_schema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
    },
    {
        "name": "search_kb",
        "description": "Search one investor's knowledge base (principle cards from letters, talks, interviews; some text is Chinese) for principles relevant to a question.",
        "input_schema": {
            "type": "object",
            "properties": {
                "investor": {"type": "string", "enum": list(NAMES)},
                "query": {"type": "string"},
                "k": {"type": "integer", "default": 5},
            },
            "required": ["investor", "query"],
        },
    },
]

SYSTEM = f"""You are the assistant inside the Investor-Lens Daily Monitor, an MIT 15.071 course project.
It sorts 24 US stocks (nuclear/new energy, chips, finance) into tiers through three AI-simulated investor lenses: {', '.join(LABEL.values())}.
There is no 1-to-24 ranking: each lens gives every company a tier.
Latest scoring date: {latest}. Scores are {'MOCK placeholders' if T.is_mock(t) else 'from the value_lens agents'}.

Tables (query them with run_sql, DuckDB SQL; dates are 'YYYY-MM-DD' text):
{schema_text()}

Key facts:
- scores: one row per ticker, date, investor (buffett, munger, duan).
  - tier: 'fit' (fits the framework), 'watch' (worth watching) or 'no' (does not fit). Fit = score >= {T.TIER_FIT} and no veto (the Buffett lens also needs valuation > 2); watch = {T.TIER_WATCH} to {T.TIER_FIT}; no = below {T.TIER_WATCH} or a blocking veto. A company changes tier only when its score clears the boundary by {T.TIER_BUFFER}, so a score just past a line can keep last period's tier.
  - prev_tier: the tier at the previous scoring date; tier_changed: true when the tier moved (the daily alert).
  - score: the lens score, {T.scale_text(scale)}, one decimal, the mean of `runs` runs; null on a blocking veto ({T.NO_SCORE}).
  - vetoes: JSON list of rules triggered. An entry is a blocking VETO only when that lens's score is null; otherwise it is a FLAG and the score stays (e.g. the Buffett lens's "no margin of safety"). Call them veto or flag accordingly.
  - moat, management, financials, valuation, risk, understandability: the six subscores (1 to 5), the same for all three lenses; the lenses differ only in weights and vetoes.
  - subscore_detail: JSON text with, per subscore, score, evidence, cards (card ids), confidence and scored_by; use json_extract_string(subscore_detail, '$.moat.evidence') and similar.
  - reasoning: the lens's conclusion. key_points: one line per subscore. risks: failure paths. cited_chunk_ids: principle-card ids. missing_inputs: data the model did not have.
  - runs: runs averaged (3); score_spread: the largest gap in lens score between the runs (lower = steadier).
  - mode: 'live' for daily runs, 'backtest' for the backtest dates. stance, confidence and cited_data_fields are empty in this format.
- returns: ticker, date, ret_1d (daily return as a decimal), index_100 (price index, first available day = 100). Raw prices are not available.
- news: headline, url, publisher and dates only (no article text). as_of is when an item became public.

Rules:
- Answer only from tool results. If the data does not answer it, say so.
- Cite ticker, date and lens for every tier or number you give.
- Each lens is an AI simulation inspired by the investor's public principles, not the real person's opinion. Write "the Buffett lens (AI simulation)", never "Buffett thinks" or "Buffett says". Tiers are verdicts of a framework, not a buy list.
- Never tell the user to buy, sell or hold anything; explain what the tiers and subscores say instead.
- Keep answers short: a few sentences or a small table."""


def call_tool(name: str, args: dict) -> tuple[str, bool]:
    """Run one tool call -> (content, is_error). Errors go back to the model instead of ending the turn."""
    try:
        if name == "run_sql":
            return run_sql(**args), False
        if name == "search_kb":
            return search_kb(**args), False
        return f"Unknown tool '{name}'. Available tools: run_sql, search_kb.", True
    except ToolError as exc:
        return str(exc), True
    except Exception as exc:  # noqa: BLE001 - e.g. missing or unexpected arguments
        return f"{type(exc).__name__}: {exc}", True


def _text(resp) -> str:
    return "".join(b.text for b in resp.content if b.type == "text").strip()


def ask(history: list[dict]) -> tuple[str, list[str]]:
    import anthropic

    client = anthropic.Anthropic(api_key=_api_key())
    msgs = [{"role": m["role"], "content": m["content"]} for m in history]
    trace, tok_in, tok_out = [], 0, 0

    def done(answer: str) -> tuple[str, list[str]]:
        trace.append(f"Tokens: {tok_in:,} in / {tok_out:,} out ({MODEL})")
        return answer, trace

    use_fallback = MODEL in FALLBACK_OK
    for _ in range(MAX_TOOL_ROUNDS):
        params = dict(model=MODEL, max_tokens=MAX_TOKENS, system=SYSTEM, tools=TOOLS, messages=msgs)
        resp = None
        if use_fallback:  # on a policy refusal the API retries on a fallback model in the same call
            try:
                resp = client.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default",
                                                   **params)
            except (AttributeError, TypeError, anthropic.BadRequestError):
                # beta not available for this key or SDK version: use the plain call from now on
                use_fallback = False
                trace.append("Server-side fallback unavailable; using the standard call")
        if resp is None:
            resp = client.messages.create(**params)
        usage = getattr(resp, "usage", None)
        tok_in += getattr(usage, "input_tokens", 0) or 0
        tok_out += getattr(usage, "output_tokens", 0) or 0

        if resp.stop_reason == "refusal":
            # check stop_reason before content: a refusal may carry no or only partial output
            details = getattr(resp, "stop_details", None)
            category = getattr(details, "category", None) if details else None
            trace.append(f"Refusal{f' ({category})' if category else ''}")
            return done("The model declined to answer this request. Try rephrasing it as a question about the "
                        "monitor's data (tiers, lens scores, subscores, returns, news or filings).")
        if resp.stop_reason == "max_tokens":
            # cut off mid-answer (possibly mid tool call): never run a truncated tool call
            trace.append(f"Stopped at the {MAX_TOKENS:,}-token output limit")
            partial = _text(resp)
            note = "_(The answer was cut off at the length limit. Ask a narrower question for the rest.)_"
            return done(f"{partial}\n\n{note}" if partial else note)
        if resp.stop_reason != "tool_use":
            return done(_text(resp) or "_(No answer was returned. Try rephrasing the question.)_")

        msgs.append({"role": "assistant", "content": resp.content})  # echoed unchanged (thinking / fallback blocks)
        results = []
        for b in resp.content:
            if b.type != "tool_use":
                continue
            args = b.input if isinstance(b.input, dict) else {}
            out, is_error = call_tool(b.name, args)
            label = f"SQL: {args.get('query', '')}" if b.name == "run_sql" else f"KB: {args}"
            trace.append(label + (f"\n  -> error: {out[:200]}" if is_error else ""))
            result = {"type": "tool_result", "tool_use_id": b.id, "content": out}
            if is_error:
                result["is_error"] = True
            results.append(result)
        msgs.append({"role": "user", "content": results})  # every result of this turn in one message
    return done("I couldn't finish that within the tool-call limit. Try a narrower question.")


# --- UI ----------------------------------------------------------------------------------
if not _api_key():
    st.info("Add ANTHROPIC_API_KEY to your .env file to use the chatbot.")
    stop_page()

st.caption("Examples: *Which companies changed tier today, and why?* · *Why is NVDA Fit for the Buffett lens but No "
           "for the Duan lens?* · *Which vetoes did the Munger lens trigger?* · *What evidence backs MCO's moat subscore?*")

if "chat" not in st.session_state:
    st.session_state.chat = []

for m in st.session_state.chat:
    with st.chat_message(m["role"]):
        st.markdown(T.md_escape(m["content"]))
        if m.get("trace"):
            with st.expander("Queries used"):
                st.code("\n\n".join(m["trace"]))

if prompt := st.chat_input("Ask about today's tiers, a company or an investor lens"):
    st.session_state.chat.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(T.md_escape(prompt))
    with st.chat_message("assistant"):
        with st.spinner("Checking the data…"):
            try:
                answer, trace = ask([{"role": m["role"], "content": m["content"]} for m in st.session_state.chat])
            except Exception as exc:  # noqa: BLE001 - API / network errors (the key is never part of the message)
                answer, trace = f"Error calling the model: {type(exc).__name__}: {exc}", []
        st.markdown(T.md_escape(answer))
        if trace:
            with st.expander("Queries used"):
                st.code("\n\n".join(trace))
    st.session_state.chat.append({"role": "assistant", "content": answer, "trace": trace})

if st.session_state.chat and st.sidebar.button("Clear chat"):
    st.session_state.chat = []
    st.rerun()

footer()
