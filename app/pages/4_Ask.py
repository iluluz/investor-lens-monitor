"""Ask the monitor: a chatbot that answers from our tables (SQL) and the investor knowledge base (RAG).

Needs ANTHROPIC_API_KEY in .env (or Streamlit secrets). Claude is used at inference only.
Tools:
  run_sql(query)                      read-only DuckDB SELECT over the loaded tables
  search_kb(investor, query, k)       ME group's knowledge base (stub until it is merged)
"""
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from appdata import NAMES, T, cards, footer, setup  # noqa: E402

try:
    from dotenv import load_dotenv

    load_dotenv(T.ROOT / ".env")
except ImportError:
    pass

# separate from ANTHROPIC_MODEL, which lulu's scoring code uses
MODEL = os.getenv("CHAT_MODEL", "claude-sonnet-5-5")
MAX_ROWS = 200
MAX_TOOL_ROUNDS = 6
FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|create|alter|attach|detach|copy|pragma|install|load|export|import|call|set|glob|read_\w+)\b"
    r"|\b(from|join)\s+['\"]",  # no reading files by path
    re.I,
)

t = setup("Ask the monitor")
latest = T.ranking_dates(t)[-1]


def _api_key():
    key = os.getenv("ANTHROPIC_API_KEY")
    if not key:
        try:
            key = st.secrets.get("ANTHROPIC_API_KEY")
        except Exception:  # noqa: BLE001 - no secrets file
            key = None
    return key


# --- data access ---------------------------------------------------------------------
@st.cache_resource
def duck():
    import duckdb

    con = duckdb.connect()
    for name, df in t.items():
        if df is None or not isinstance(df, pd.DataFrame) or df.empty:
            continue
        df = df.copy()
        for c in df.columns:  # list columns -> text so DuckDB can register them
            if df[c].dtype == object and df[c].map(lambda v: isinstance(v, (list, tuple)) or hasattr(v, "tolist")).any():
                df[c] = df[c].map(lambda v: ", ".join(T.as_list(v)))
        con.register(name, df)
    return con


def schema_text() -> str:
    lines = []
    for name, df in t.items():
        if isinstance(df, pd.DataFrame) and not df.empty:
            lines.append(f"- {name} ({len(df)} rows): " + ", ".join(df.columns))
    return "\n".join(lines)


def run_sql(query: str) -> str:
    q = query.strip().rstrip(";")
    if ";" in q or not re.match(r"^\s*(select|with)\b", q, re.I) or FORBIDDEN.search(q):
        return "Refused: only a single read-only SELECT (or WITH ... SELECT) is allowed."
    try:
        df = duck().execute(q).fetchdf()
    except Exception as exc:  # noqa: BLE001
        return f"SQL error: {exc}"
    note = f"\n(showing {MAX_ROWS} of {len(df)} rows)" if len(df) > MAX_ROWS else ""
    return df.head(MAX_ROWS).to_csv(index=False)[:12000] + note


def search_kb(investor: str, query: str, k: int = 5) -> str:
    """Investor knowledge base, best source available:
    1. src.kb.search.search_kb (the agreed interface lulu's scoring uses),
    2. src.kb.search_kb (Jack's vector DB; needs the local index built),
    3. keyword search over the committed card files (always works offline).
    """
    k = int(k)
    before = T.kb_before(investor, latest)  # Buffett <= 2025 rule
    chunks, used = None, ""
    try:
        from src.kb.search import search_kb as _s

        chunks, used = _s(investor, query, k=k, before_date=before), "src.kb.search"
    except Exception:  # noqa: BLE001 - not built / not merged
        try:
            from src.kb import search_kb as _j

            rows = _j(query, lens=investor, k=k, before_date=before)
            chunks = [{"id": r.get("card_id"), "investor": investor, "source_id": r.get("source"),
                       "date": r.get("date"), "type": "card",
                       "text": f"{r.get('quote', '')} | {r.get('principle', '')}"} for r in rows]
            used = "src.kb (vector DB)"
        except Exception:  # noqa: BLE001
            chunks, used = T.keyword_cards(cards(), investor, query, k, before), "keyword search over cards"
    out = [{key: (c.get(key) if isinstance(c, dict) else getattr(c, key, None))
            for key in ("id", "investor", "source_id", "date", "type", "text")} for c in chunks or []]
    if not out:
        return f"No matching principles found ({used})."
    return json.dumps({"retrieval": used, "chunks": out}, ensure_ascii=False, default=str)[:12000]


TOOLS = [
    {
        "name": "run_sql",
        "description": "Run one read-only DuckDB SELECT over the monitor's tables and get CSV back. Tables and columns are listed in the system prompt.",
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
It ranks 24 US stocks (nuclear/new energy, chips, finance) through three simulated investor lenses: {', '.join(NAMES.values())}.
Latest ranking date: {latest}. Scores are {'MOCK placeholders' if T.is_mock(t) else 'from the live investor agents'}.

Tables (query them with run_sql, DuckDB SQL; dates are 'YYYY-MM-DD' text):
{schema_text()}

Key facts:
- scores: one row per ticker, date, investor; score is -100..100, plus confidence, reasoning, cited_chunk_ids.
- ranking: per date, score_<investor> are z-scores across tickers; composite = their mean; rank_overall 1 = strongest; disagreement = max minus min of the z-scores.
- investor ids: buffett, munger, duan.

Rules:
- Answer only from tool results. If the data does not answer it, say so.
- Cite ticker, date and investor for every number you give.
- The investor views are AI simulations, not the real people's opinions. The ranking is a signal, not a buy list.
- Never tell the user to buy, sell or hold anything; explain what the signals say instead.
- Keep answers short: a few sentences or a small table."""


def ask(history: list[dict]) -> tuple[str, list[str]]:
    import anthropic

    client = anthropic.Anthropic(api_key=_api_key())
    msgs = [{"role": m["role"], "content": m["content"]} for m in history]
    trace = []
    for _ in range(MAX_TOOL_ROUNDS):
        resp = client.messages.create(model=MODEL, max_tokens=1500, system=SYSTEM, tools=TOOLS, messages=msgs)
        if resp.stop_reason != "tool_use":
            return "".join(b.text for b in resp.content if b.type == "text"), trace
        msgs.append({"role": "assistant", "content": resp.content})
        results = []
        for b in resp.content:
            if b.type != "tool_use":
                continue
            if b.name == "run_sql":
                out = run_sql(b.input.get("query", ""))
                trace.append(f"SQL: {b.input.get('query', '')}")
            else:
                out = search_kb(**b.input)
                trace.append(f"KB: {b.input}")
            results.append({"type": "tool_result", "tool_use_id": b.id, "content": out})
        msgs.append({"role": "user", "content": results})
    return "I couldn't finish that within the tool-call limit. Try a narrower question.", trace


# --- UI ----------------------------------------------------------------------------------
if not _api_key():
    st.info("Add ANTHROPIC_API_KEY to your .env file to use the chatbot.")
    st.stop()

st.caption("Examples: *Why is the top-ranked stock first today?* · *Which chips names do Munger and Duan disagree on most?* · "
           "*How has NVDA's Buffett score moved this month?*")

if "chat" not in st.session_state:
    st.session_state.chat = []

for m in st.session_state.chat:
    with st.chat_message(m["role"]):
        st.markdown(m["content"])
        if m.get("trace"):
            with st.expander("Queries used"):
                st.code("\n\n".join(m["trace"]))

if prompt := st.chat_input("Ask about today's ranking, a ticker or an investor lens"):
    st.session_state.chat.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)
    with st.chat_message("assistant"):
        with st.spinner("Checking the data…"):
            try:
                answer, trace = ask([{"role": m["role"], "content": m["content"]} for m in st.session_state.chat])
            except Exception as exc:  # noqa: BLE001
                answer, trace = f"Error calling the model: {exc}", []
        st.markdown(answer)
        if trace:
            with st.expander("Queries used"):
                st.code("\n\n".join(trace))
    st.session_state.chat.append({"role": "assistant", "content": answer, "trace": trace})

if st.session_state.chat and st.sidebar.button("Clear chat"):
    st.session_state.chat = []
    st.rerun()

footer()
