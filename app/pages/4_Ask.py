"""Ask the monitor: a chatbot that answers from our tables (SQL) and the investor knowledge base (RAG).

Needs ANTHROPIC_API_KEY in .env (or Streamlit secrets). Claude is used at inference only.
Without a key, or after a failed API call, the page offers direct lookups instead: fixed read-only SQL
questions on the stored tables and a keyword search of the principle cards, labelled as not AI answers.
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

from appdata import INV, LABEL, NAMES, SHORT, T, cards, date_picker, footer, setup, stop_page  # noqa: E402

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
    if df.empty:  # a bare CSV header is easy to misread: say it
        return "(0 rows) columns: " + ", ".join(map(str, df.columns))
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


# --- direct lookups: no AI, fixed read-only SQL on the stored tables ------------------------------
DIRECT = "Direct lookup, not an AI answer"
LOOKUPS = {
    "changes": "Tier changes by lens, with reasons",
    "fit": "Fit for all three lenses, and for two",
    "vetoes": "Vetoes (no score) and flags (score kept)",
    "disagree": "Where the lenses disagree",
}


def sql_df(query: str, params: list) -> pd.DataFrame:
    """One fixed SELECT on the same locked DuckDB connection the chatbot uses (no file access)."""
    check_single_select(query)
    return duck().execute(query, params).fetchdf()


def lens_tier(inv: str, tier, score) -> str:
    s = "no score" if T._na(score) else T.fmt_score(score, scale)
    return f"{SHORT[inv]} {T.TIER_LABEL.get(tier, tier)} ({s})"


def show_changes(d: str) -> None:
    df = sql_df("SELECT investor, ticker, prev_tier, tier, score, vetoes, reasoning FROM scores "
                "WHERE date = ? AND tier_changed ORDER BY ticker", [d])
    if df.empty:
        st.markdown("None: no company changed tier on this date.")
        return
    for inv in INV:
        g = df[df["investor"] == inv]
        st.markdown(f"**{LABEL[inv]}**")
        lines = [f"- **{r.ticker}** {'–' if T._na(r.prev_tier) else r.prev_tier} → {r.tier} ({T.fmt_score(r.score, scale)})"
                 + (f" · {T.md_escape(T.veto_flag(r._asdict()))}" if T.veto_flag(r._asdict()) else "")
                 + f"  \n  {T.md_escape(T.first_sentence(r.reasoning, 220))}" for r in g.itertuples(index=False)]
        st.markdown("\n".join(lines) or "None.")


def show_fit(d: str) -> None:
    df = sql_df("SELECT ticker, any_value(sector) AS sector, count(*) FILTER (WHERE tier = 'fit') AS n_fit, "
                "bool_or(investor = 'buffett' AND tier = 'fit') AS buffett, bool_or(investor = 'munger' AND tier = 'fit') AS munger, "
                "bool_or(investor = 'duan' AND tier = 'fit') AS duan FROM scores WHERE date = ? "
                "GROUP BY ticker HAVING count(*) FILTER (WHERE tier = 'fit') >= 2 ORDER BY n_fit DESC, ticker", [d])
    for n, title in ((3, "Fit for all three lenses"), (2, "Fit for two lenses")):
        g = df[df["n_fit"] == n]
        items = [f"**{r.ticker}** ({r.sector})" + ("" if n == 3 else f": {', '.join(SHORT[i] for i in INV if getattr(r, i))}")
                 for r in g.itertuples(index=False)]
        st.markdown(f"**{title}** ({len(g)}): " + ("; ".join(items) or "none"))


def show_vetoes(d: str) -> None:
    df = sql_df("SELECT investor, ticker, score, vetoes, CASE WHEN score IS NULL THEN 'veto' ELSE 'flag' END AS kind "
                "FROM scores WHERE date = ? AND vetoes IS NOT NULL AND vetoes NOT IN ('', '[]') ORDER BY ticker", [d])
    for kind, title in (("veto", "Vetoes (no score)"), ("flag", "Flags (score kept)")):
        st.markdown(f"**{title}**")
        g = df[df["kind"] == kind]
        if g.empty:
            st.markdown("None.")
        for inv in INV:
            rules: dict = {}
            for r in g[g["investor"] == inv].itertuples(index=False):
                for v in T.as_list(r.vetoes):
                    rules.setdefault(v.strip().rstrip("."), []).append(r.ticker)
            if rules:
                st.markdown("\n".join(f"- {SHORT[inv]}: {T.md_escape(v)}: {', '.join(tks)}" for v, tks in rules.items()))


def show_disagree(d: str) -> None:
    df = sql_df("SELECT ticker, any_value(sector) AS sector, "
                + ", ".join(f"max(CASE WHEN investor = '{i}' THEN tier END) AS tier_{i}, "
                            f"max(CASE WHEN investor = '{i}' THEN score END) AS score_{i}" for i in INV)
                + " FROM scores WHERE date = ? GROUP BY ticker HAVING bool_or(tier = 'fit') AND bool_or(tier = 'no') "
                  "ORDER BY ticker", [d])
    if df.empty:
        st.markdown("None: no company is Fit for one lens and No for another on this date.")
    for r in df.itertuples(index=False):
        st.markdown(f"- **{r.ticker}** ({r.sector}): "
                    + " · ".join(lens_tier(i, getattr(r, f"tier_{i}"), getattr(r, f"score_{i}")) for i in INV))


SHOW = {"changes": show_changes, "fit": show_fit, "vetoes": show_vetoes, "disagree": show_disagree}


def direct_lookups(reason: str) -> None:
    st.subheader("No AI right now: direct lookups")
    st.caption(f"{reason} The answers below come straight from the stored tables with fixed read-only SQL "
               "(the same locked connection the chatbot uses), not from the AI.")
    d = date_picker(t, key="date_ask")
    for col, (key, label) in zip(st.columns(len(LOOKUPS)), LOOKUPS.items()):
        if col.button(label, key=f"lookup_{key}", width="stretch"):
            st.session_state["lookup"] = key
    choice = st.session_state.get("lookup")
    if choice in SHOW:
        with st.container(border=True):
            st.caption(f"{DIRECT} · {LOOKUPS[choice]} · {T.date_label(t, d)}")
            SHOW[choice](d)

    st.markdown("**Search the principle cards**")
    left, right = st.columns([3, 1])
    q = left.text_input("Keyword (English or Chinese)", key="card_query",
                        placeholder="e.g. circle of competence, moat, 能力圈")
    who = right.selectbox("Lens", ["all", *INV], key="card_lens", format_func=lambda i: "All lenses" if i == "all" else SHORT[i])
    if q.strip():
        registry = cards()
        hits, seen = [], set()
        for inv in (INV if who == "all" else [who]):
            for h in T.keyword_cards(registry, inv, q, 10, d):  # cards public by the selected date
                if h["id"] not in seen:
                    seen.add(h["id"])
                    hits.append(h)
        with st.container(border=True):
            st.caption(f"{DIRECT} · principle cards matching '{T.md_escape(q.strip())}' · {len(hits[:15])} shown")
            if not hits:
                st.markdown("No matching cards.")
            for h in hits[:15]:
                c = registry.get(h["id"], {})
                st.markdown(f"- `{h['id']}` · {SHORT.get(h['investor'], h['investor'])} · "
                            f"{T.md_escape(c.get('principle', ''))} · *{T.card_source_md(c)}*")


# --- UI ----------------------------------------------------------------------------------
if not _api_key():
    direct_lookups("No ANTHROPIC_API_KEY is set, so the chatbot is off.")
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
                st.session_state["ai_down"] = None
            except Exception as exc:  # noqa: BLE001 - API / network errors (the key is never part of the message)
                st.session_state["ai_down"] = type(exc).__name__
                answer, trace = (f"The AI is not available right now ({type(exc).__name__}). "
                                 "Use the direct lookups below."), []
        st.markdown(T.md_escape(answer))
        if trace:
            with st.expander("Queries used"):
                st.code("\n\n".join(trace))
    st.session_state.chat.append({"role": "assistant", "content": answer, "trace": trace})

if st.session_state.get("ai_down"):
    st.divider()
    direct_lookups(f"The last AI call failed ({st.session_state['ai_down']}).")

if st.session_state.chat and st.sidebar.button("Clear chat"):
    st.session_state.chat = []
    st.rerun()

footer()
