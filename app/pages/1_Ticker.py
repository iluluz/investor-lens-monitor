"""Ticker drill-down: price, score history, each lens's reasoning, news and filings."""
import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import altair as alt  # noqa: E402
import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from appdata import INV, NAMES, T, cards, date_picker, footer, setup  # noqa: E402

t = setup("Ticker view")
date = date_picker(t, key="date_ticker")
day = T.day_view(t, date)

tickers = day["ticker"].tolist()
default = st.query_params.get("ticker", tickers[0])
ticker = st.sidebar.selectbox("Ticker", tickers, index=tickers.index(default) if default in tickers else 0)
st.query_params["ticker"] = ticker
row = day[day["ticker"] == ticker].iloc[0]

uni = t["universe"]
name = uni.loc[uni["ticker"] == ticker, "name"]
name = name.iloc[0] if len(name) and str(name.iloc[0]) not in ("", "nan") else ""
st.header(f"{ticker} {('· ' + name) if name else ''}")
st.caption(f"{row['sector']} · overall #{int(row['rank_overall'])} of {len(day)} · sector #{int(row['rank_sector'])} · "
           f"composite {row['composite']:+.2f} · disagreement {row['disagreement']:.2f}")

# --- each lens ------------------------------------------------------------------
s = T.scores_on(t, date)
cols = st.columns(len(INV))
for col, inv in zip(cols, INV):
    r = s[(s["ticker"] == ticker) & (s["investor"] == inv)]
    with col, st.container(border=True):
        st.markdown(f"### {NAMES[inv]}")
        if r.empty:
            st.info("No score for this date.")
            continue
        r = r.iloc[-1]
        conf = r.get("confidence")
        stance = r.get("stance") if isinstance(r.get("stance"), str) else None
        st.metric("Score", f"{int(r['score']):+d}", " · ".join(x for x in (stance, f"confidence {float(conf):.2f}" if pd.notna(conf) else None) if x) or None,
                  delta_color="off")
        st.write(r.get("reasoning", ""))
        kp, risks = T.as_list(r.get("key_points")), T.as_list(r.get("risks"))
        if kp:
            st.markdown("**Strengths:** " + "; ".join(kp))
        if risks:
            st.markdown("**Risks:** " + "; ".join(risks))
        chunks = T.as_list(r.get("cited_chunk_ids"))
        fields = T.as_list(r.get("cited_data_fields"))
        with st.expander(f"Evidence cited ({len(chunks)} principles, {len(fields)} data fields)"):
            kb = cards()
            for cid in chunks:
                c = kb.get(cid)
                if c:
                    quote = f"> {c['quote']}\n\n" if c.get("quote") else ""
                    st.markdown(f"`{cid}` · *{c.get('source', '')}*\n\n{quote}{c.get('principle', '')}")
                else:
                    st.markdown(f"`{cid}`")
            st.markdown("**Data fields:** " + (", ".join(f"`{f}`" for f in fields) or "none"))
            meta = [f"{k}: {r[k]}" for k in ("model", "mode", "kb_version", "as_of") if k in r.index and pd.notna(r[k])]
            if meta:
                st.caption(" · ".join(meta))

# --- history ------------------------------------------------------------------------
left, right = st.columns(2)
with left:
    st.subheader("Price (adjusted close)")
    p = t.get("prices")
    if p is not None and not p.empty:
        g = p[(p["ticker"] == ticker) & (p["date"] <= date)].tail(260)
        st.line_chart(g.set_index(pd.to_datetime(g["date"]))["px"], height=280)
    else:
        st.info("No price table yet.")
with right:
    st.subheader("Investor scores over time")
    sc = t.get("scores")
    if sc is not None and not sc.empty:
        h = sc[(sc["ticker"] == ticker) & (sc["date"] <= date)]
        h = h.pivot_table(index="date", columns="investor", values="score", aggfunc="last").reindex(columns=INV)
        h.columns = [NAMES[c] for c in h.columns]
        h.index = pd.to_datetime(h.index)
        st.line_chart(h, height=280)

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
        n = n[(n["ticker"] == ticker) & (n["date"] >= start) & (n["date"] <= date)]
        n = n.sort_values("published_at" if "published_at" in n.columns else "date", ascending=False).head(15)
        if n.empty:
            st.caption("No news in the last 14 days.")
        for _, r in n.iterrows():
            pub = f" · {r['publisher']}" if "publisher" in n.columns and pd.notna(r.get("publisher")) else ""
            st.markdown(f"- {r['date']} [{r.get('headline', '')}]({r.get('url', '')}){pub}")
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
            st.markdown(f"- {r[dcol]} [{r['form']}]({r.get('url', '')})")
    else:
        st.caption("No filings table yet.")

footer()
