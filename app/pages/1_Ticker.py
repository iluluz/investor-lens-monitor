"""Ticker drill-down: cumulative return, score history, each lens's reasoning, news and filings."""
import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import altair as alt  # noqa: E402
import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from appdata import INV, LABEL, T, cards, date_picker, footer, setup  # noqa: E402

t = setup("Ticker view")
date = date_picker(t, key="date_ticker")
day = T.day_view(t, date)
scale = t.get("score_scale", "pm100")

tickers = day["ticker"].tolist()
default = st.query_params.get("ticker", tickers[0])
ticker = st.sidebar.selectbox("Ticker", tickers, index=tickers.index(default) if default in tickers else 0)
st.query_params["ticker"] = ticker
row = day[day["ticker"] == ticker].iloc[0]

uni = t["universe"]
name = uni.loc[uni["ticker"] == ticker, "name"]
name = name.iloc[0] if len(name) and str(name.iloc[0]) not in ("", "nan") else ""
st.header(f"{ticker} {('· ' + name) if name else ''}")
comp = "–" if pd.isna(row["composite"]) else f"{row['composite']:+.2f}"
spread = "–" if pd.isna(row["disagreement"]) else f"{row['disagreement']:.2f}"
st.caption(f"{row['sector']} · overall #{int(row['rank_overall'])} of {len(day)} · sector #{int(row['rank_sector'])} · "
           f"composite {comp} · disagreement {spread}")

# --- each lens ------------------------------------------------------------------
s = T.scores_on(t, date)
cols = st.columns(len(INV))
for col, inv in zip(cols, INV):
    r = s[(s["ticker"] == ticker) & (s["investor"] == inv)]
    with col, st.container(border=True):
        st.markdown(f"### {LABEL[inv]}")
        if r.empty:
            st.info(f"{T.NO_SCORE.capitalize()} for this date.")
            continue
        r = r.iloc[-1]
        conf = r.get("confidence")
        stance = r.get("stance") if isinstance(r.get("stance"), str) else None
        delta = " · ".join(x for x in (stance, f"confidence {float(conf):.2f}" if pd.notna(conf) else None) if x) or None
        st.metric(f"Score ({T.scale_text(scale)})", T.fmt_score(r.get("score"), scale), delta, delta_color="off")
        st.markdown(T.md_escape(r.get("reasoning", "")))
        kp, risks = T.as_list(r.get("key_points")), T.as_list(r.get("risks"))
        if kp:
            st.markdown("**Strengths:** " + T.md_escape("; ".join(kp)))
        if risks:
            st.markdown("**Risks:** " + T.md_escape("; ".join(risks)))
        chunks = T.as_list(r.get("cited_chunk_ids"))
        fields = T.as_list(r.get("cited_data_fields"))
        with st.expander(f"Evidence cited ({len(chunks)} principles, {len(fields)} data fields)"):
            kb = cards()
            for cid in chunks:
                c = kb.get(cid)
                if c:
                    quote = f"> {T.md_escape(c['quote'])}\n\n" if c.get("quote") else ""
                    src = T.md_link(c.get("source") or "source", c.get("url"))
                    st.markdown(f"`{cid}` · *{src}*\n\n{quote}{T.md_escape(c.get('principle', ''))}")
                else:
                    st.markdown(f"`{cid}`")
            st.markdown("**Data fields:** " + (", ".join(f"`{f}`" for f in fields) or "none"))
            meta = [f"{k}: {r[k]}" for k in ("model", "mode", "kb_version", "as_of") if k in r.index and pd.notna(r[k])]
            if meta:
                st.caption(" · ".join(meta))

# --- history ------------------------------------------------------------------------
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
    sc = t.get("scores")
    if sc is not None and not sc.empty:
        h = sc[(sc["ticker"] == ticker) & (sc["date"] <= date)].assign(score=lambda d: pd.to_numeric(d["score"], errors="coerce"))
        h = h.groupby(["date", "investor"])["score"].last().unstack("investor").reindex(columns=INV)
        h.columns = [LABEL[c] for c in h.columns]
        h.index = pd.to_datetime(h.index)
        st.line_chart(h, height=280)
        st.caption(f"Raw lens scores, {T.scale_text(scale)}; gaps = {T.NO_SCORE}.")

rk = t["ranking"]
rh = rk[(rk["ticker"] == ticker) & (rk["date"] <= date)][["date", "rank_overall"]]
if len(rh) > 1:
    st.subheader("Overall rank over time")
    rank_chart = (
        alt.Chart(rh.assign(date=pd.to_datetime(rh["date"])))
        .mark_line(point=True)
        .encode(
            x=alt.X("date:T", title=None),
            y=alt.Y("rank_overall:Q", title="rank (1 = strongest)", scale=alt.Scale(reverse=True, domain=[1, len(day)])),
            tooltip=[alt.Tooltip("date:T"), "rank_overall"],
        )
        .properties(height=200, width="container")
    )
    st.altair_chart(rank_chart)

# --- news and filings -----------------------------------------------------------------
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
