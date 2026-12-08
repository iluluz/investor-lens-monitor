"""Ticker drill-down: tier and vetoes per lens, the six subscores with evidence, stability, history, news, filings."""
import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from appdata import INV, LABEL, SHORT, T, cards, date_picker, footer, score_history, setup  # noqa: E402

t = setup("Ticker view")
date = date_picker(t, key="date_ticker")
scale = t.get("score_scale", "lens5")
day = T.day_scores(t, date)

tickers = sorted(day["ticker"].unique().tolist())
default = st.query_params.get("ticker", tickers[0])
ticker = st.sidebar.selectbox("Company", tickers, index=tickers.index(default) if default in tickers else 0)
st.query_params["ticker"] = ticker
rows = day[day["ticker"] == ticker].set_index("investor")
kb = cards()


def card_md(cid: str) -> str:
    c = kb.get(cid)
    if not c:
        return f"`{cid}`"
    src = T.card_source_md(c)  # a public link, or the source title + "(no public link)"
    quote = f" “{T.md_escape(c['quote'])}”" if c.get("quote") else ""
    return f"`{cid}` {T.md_escape(c.get('principle', ''))}{quote} · *{src}*"


first = rows.iloc[0]
name = first.get("name") if str(first.get("name", "")) not in ("", "nan") else ""
n_fit = int((rows["tier"] == "fit").sum())
st.header(f"{ticker}{(' · ' + name) if name else ''}")
st.caption(f"{first['sector']} · Fit for {n_fit} of 3 lenses · {T.date_label(t, date)}")

# key_points (one line per subscore): once above the six subscores when every lens has the same list,
# otherwise under each lens's conclusion
kp = {inv: T.as_list(rows.loc[inv].get("key_points")) for inv in INV if inv in rows.index}
shared_kp = len({tuple(v) for v in kp.values()}) == 1


def kp_md(lines: list[str]) -> str:
    return "\n".join(f"- {T.md_escape(x)}" for x in lines)


# --- each lens: stored tier, score, previous tier, veto or flag, buffer note, conclusion ---------------
for col, inv in zip(st.columns(len(INV)), INV):
    with col, st.container(border=True):
        st.markdown(f"### {LABEL[inv]}")
        if inv not in rows.index:
            st.info(f"{T.NO_SCORE.capitalize()} for this date.")
            continue
        r = rows.loc[inv]
        prev = r.get("prev_tier")
        moved = bool(r.get("tier_changed"))
        delta = None if T._na(prev) else (f"{prev} → {r['tier']}" if moved else f"previous: {prev}")
        # always the STORED tier (src/agents/tiers.py applies the buffer); never recomputed from the score
        st.metric(f"Tier · score ({T.scale_text(scale)})",
                  f"{T.TIER_LABEL.get(r['tier'], r['tier'])} · {T.fmt_score(r.get('score'), scale)}", delta,
                  delta_color="off")
        st.caption(T.TIER_TEXT.get(r["tier"], ""))
        if note := T.tier_note(r["tier"], r.get("score"), inv, r.get("valuation")):
            st.caption(f"ℹ️ {note}")
        vetoes, flags = T.veto_split(r)
        for v in vetoes:
            st.warning(f"Veto (no score): {T.md_escape(v)}", icon="⛔")
        for v in flags:
            st.info(f"Flag: {T.md_escape(v)} (score kept)", icon="🚩")
        st.markdown(T.md_escape(r.get("reasoning", "")))
        if kp.get(inv) and not shared_kp:
            st.markdown(kp_md(kp[inv]))
        lens_cards = T.as_list(r.get("cited_chunk_ids"))
        with st.expander(f"Principle cards cited ({len(lens_cards)})"):
            for cid in lens_cards:
                st.markdown(f"- {card_md(cid)}")
            meta = [f"{k}: {r[k]}" for k in ("model", "mode", "kb_version", "runs") if k in r.index and not T._na(r[k])]
            if meta:
                st.caption(" · ".join(meta))

# --- six subscores (the same inputs for all three lenses) ---------------------------------------------
st.subheader("Six subscores")
st.caption("Each subscore is 1 to 5 (mean of the runs) and is shared by all three lenses; the lenses differ only in "
           "their weights and veto rules (docs/value_lens.md).")
if shared_kp and next(iter(kp.values()), []):
    st.markdown(kp_md(next(iter(kp.values()))))  # the same for every lens: shown once
detail = T.as_dict(first.get("subscore_detail"))
for col, k in zip(st.columns(len(T.SUBSCORES)), T.SUBSCORES):
    v = first.get(k)
    conf = (detail.get(k) or {}).get("confidence")
    col.metric(T.SUBSCORE_LABEL[k], "–" if T._na(v) else f"{float(v):.1f} / 5",
               f"confidence {conf}" if conf else None, delta_color="off")

with st.expander("Subscore detail: evidence, cited cards, confidence"):
    if not detail:
        st.caption("No subscore detail in this scores table.")
    for k in T.SUBSCORES:
        d = detail.get(k) or {}
        if not d:
            continue
        by = d.get("scored_by")
        st.markdown(f"**{T.SUBSCORE_LABEL[k]}** · {'–' if T._na(d.get('score')) else d.get('score')} / 5"
                    + (f" · confidence {d['confidence']}" if d.get("confidence") else "")
                    + (f" · scored by {by}" if by else ""))
        if d.get("how_it_makes_money"):
            st.markdown(f"*How it makes money:* {T.md_escape(d['how_it_makes_money'])}")
        if d.get("evidence"):
            st.markdown(T.md_escape(d["evidence"]))
        for cid in T.as_list(d.get("cards")):
            st.markdown(f"- {card_md(cid)}")

left, right = st.columns(2)
with left:
    risks = T.as_list(first.get("risks"))
    st.markdown("**Failure paths (risk subscore)**")
    st.markdown("\n".join(f"- {T.md_escape(x)}" for x in risks) if risks else "None listed.")
    missing = T.as_list(first.get("missing_inputs"))
    with st.expander(f"Missing inputs ({len(missing)}): data the model did not have"):
        st.markdown("\n".join(f"- {T.md_escape(x)}" for x in missing) if missing else "None.")
with right:
    st.markdown("**Stability**")
    runs = first.get("runs")

    def spread(inv: str) -> str:
        v = rows.loc[inv].get("score_spread")
        return "–" if T._na(v) else f"{float(v):.1f}"

    spreads = [f"{SHORT[i]} {spread(i)}" for i in INV if i in rows.index]
    st.markdown(f"{'–' if T._na(runs) else int(runs)} runs averaged. Largest gap in lens score between the runs: "
                + ", ".join(spreads) + " (lower = steadier).")

# --- history ------------------------------------------------------------------------------------------
left, right = st.columns(2)
with left:
    st.subheader("Cumulative return (%)")
    p = t.get("prices")
    g = p[(p["ticker"] == ticker) & (p["date"] <= date)].dropna(subset=["px"]).tail(260) if p is not None and not p.empty else None
    if g is not None and len(g) > 1:
        # derived returns only: raw vendor prices are not shown (R8)
        cum = (g["px"] / g["px"].iloc[0] - 1) * 100
        st.line_chart(pd.Series(cum.to_numpy(), index=pd.to_datetime(g["date"]), name="cumulative return %"), height=280)
        st.caption(f"Since {g['date'].iloc[0]} (adjusted for splits and dividends).")
    else:
        st.info("No return history yet.")
with right:
    st.subheader("Lens scores over time")
    sc = t["scores"]
    hist = sc[(sc["ticker"] == ticker) & (sc["date"] <= date)]
    if hist["date"].nunique() > 1:
        st.altair_chart(score_history(hist, scale))
        st.caption(f"Dashed lines: tier thresholds. A gap = {T.NO_SCORE}. Backtest dates are included.")
    else:
        st.caption("Only one scoring date so far.")

tiers = hist.pivot_table(index="date", columns="investor", values="tier", aggfunc="first").reindex(columns=INV)
tiers = tiers.sort_index(ascending=False).rename(columns=SHORT).map(lambda v: T.TIER_LABEL.get(v, "–"))
tiers.index = [T.date_label(t, d) for d in tiers.index]
with st.expander(f"Tier history ({len(tiers)} dates)"):
    st.dataframe(tiers)

# --- news and filings -----------------------------------------------------------------------------------
left, right = st.columns(2)
with left:
    st.subheader("Recent news")
    n = t.get("news")
    if n is not None and not n.empty:
        start = (pd.Timestamp(date) - timedelta(days=14)).strftime("%Y-%m-%d")
        n, ncol = T.news_window(n[n["ticker"] == ticker], start, date)  # by as_of: no look-ahead
        n = n.sort_values("published_at" if "published_at" in n.columns else ncol, ascending=False).head(15)
        if n.empty:
            st.caption("No news in the last 14 days.")
        for _, r in n.iterrows():
            pub = f" · {T.md_escape(r['publisher'])}" if "publisher" in n.columns and pd.notna(r.get("publisher")) else ""
            st.markdown(f"- {r[ncol]} {T.md_link(r.get('headline', ''), r.get('url'))}{pub}")
    else:
        st.caption("No news table yet.")
with right:
    st.subheader("SEC filings")
    f = t.get("filings")
    if f is not None and not f.empty:
        dcol = "as_of_date" if "as_of_date" in f.columns else "date"
        f = f[(f["ticker"] == ticker) & (f[dcol] <= date)].sort_values(dcol, ascending=False).head(15)
        if f.empty:
            st.caption("No filings yet.")
        for _, r in f.iterrows():
            st.markdown(f"- {r[dcol]} {T.md_link(r['form'], r.get('url'))}")
    else:
        st.caption("No filings table yet.")

footer()
