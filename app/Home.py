"""Investor-Lens Daily Monitor: Today page.

Run from the repo root:  streamlit run app/Home.py
"""
import altair as alt
import pandas as pd
import streamlit as st

from appdata import INV, LABEL, SHORT, T, date_picker, footer, refresh_button, setup

t = setup("Investor-Lens Daily Monitor")
date = date_picker(t)
refresh_button()
day = T.day_view(t, date)
scale = t.get("score_scale", "pm100")
lo, hi = T.SCALES[scale]

sectors = sorted(day["sector"].dropna().unique().tolist())
pick = st.sidebar.multiselect("Sectors", sectors, default=sectors)
view = day[day["sector"].isin(pick)] if pick else day

# --- headline numbers ---------------------------------------------------------
c1, c2, c3, c4 = st.columns(4)
top = day.iloc[0]
c1.metric("Strongest today", top["ticker"], f"composite {top['composite']:+.2f}", delta_color="off")
if day["disagreement"].notna().any():
    dis = day.loc[day["disagreement"].idxmax()]
    c2.metric("Most disputed", dis["ticker"], f"spread {dis['disagreement']:.2f}", delta_color="off")
else:
    c2.metric("Most disputed", "–")
if day["rank_change"].notna().any():
    up = day.loc[pd.to_numeric(day["rank_change"]).idxmax()]
    c3.metric("Biggest riser", up["ticker"], f"+{int(up['rank_change'])} places")
else:
    c3.metric("Biggest riser", "–")
c4.metric("Universe", f"{len(day)} stocks", f"{len(sectors)} sectors", delta_color="off")

# --- ranking table --------------------------------------------------------------
st.subheader(f"Ranking for {date}")
has_raw = T.use_raw(day)
st.caption("Rank 1 = strongest composite of the three lens z-scores. "
           + (f"Bars show raw lens scores ({T.scale_text(scale)}); an empty bar means {T.NO_SCORE}. "
              if has_raw else "Lens columns are z-scores (raw scores not available). ")
           + "Every lens is an AI simulation, not the investor's own view.")
cols = ["rank_overall", "rank_change", "ticker", "sector"]
cols += [f"raw_{i}" for i in INV] if has_raw else [f"score_{i}" for i in INV]
cols += ["composite", "disagreement", "rank_sector"]
cols += [c for c in ("ret_1d", "ret_1m") if c in view.columns]

table = view[cols].copy()
table["rank_change"] = pd.to_numeric(table["rank_change"], errors="coerce")
for c in ("ret_1d", "ret_1m"):
    if c in table.columns:
        table[c] = table[c] * 100

cfg = {
    "rank_overall": st.column_config.NumberColumn("#", width="small"),
    "rank_change": st.column_config.NumberColumn("vs prev", format="%+d", help="Places moved since the previous ranking date"),
    "ticker": st.column_config.TextColumn("Ticker"),
    "sector": st.column_config.TextColumn("Sector"),
    "composite": st.column_config.NumberColumn("Composite (z)", format="%+.2f"),
    "disagreement": st.column_config.NumberColumn("Disagreement", format="%.2f", help="Max minus min of the three z-scores"),
    "rank_sector": st.column_config.NumberColumn("Sector rank", width="small"),
    "ret_1d": st.column_config.NumberColumn("1d %", format="%+.1f"),
    "ret_1m": st.column_config.NumberColumn("1m %", format="%+.1f"),
}
for i in INV:
    if has_raw:
        cfg[f"raw_{i}"] = st.column_config.ProgressColumn(
            SHORT[i], min_value=lo, max_value=hi, format="%.1f" if scale == "lens5" else "%+d",
            help=f"{LABEL[i]}; empty = {T.NO_SCORE}")
    else:
        cfg[f"score_{i}"] = st.column_config.NumberColumn(f"{SHORT[i]} (z)", format="%+.2f", help=LABEL[i])

st.dataframe(table, column_config=cfg, hide_index=True, height=min(38 * (len(table) + 1), 940))

# --- heatmap ----------------------------------------------------------------------
left, right = st.columns([3, 2])
with left:
    st.subheader("Three lenses side by side")
    vcol = "raw_" if has_raw else "score_"
    long = view.melt(id_vars=["ticker", "rank_overall"], value_vars=[f"{vcol}{i}" for i in INV],
                     var_name="investor", value_name="score")
    long["investor"] = long["investor"].str.replace(vcol, "", regex=False).map(SHORT)
    dom = [lo, hi] if has_raw else [-2.5, 2.5]
    mid = (lo + hi) / 2 if has_raw else 0
    order = view.sort_values("rank_overall")["ticker"].tolist()
    st.caption(f"AI-simulated lenses; blank cell = {T.NO_SCORE}.")
    heat = (
        alt.Chart(long)
        .mark_rect()
        .encode(
            x=alt.X("investor:N", title=None, sort=[SHORT[i] for i in INV], axis=alt.Axis(orient="top", labelAngle=0)),
            y=alt.Y("ticker:N", title=None, sort=order),
            color=alt.Color("score:Q", scale=alt.Scale(scheme="redblue", domain=dom, domainMid=mid), title="score"),
            tooltip=["ticker", alt.Tooltip("investor:N", title="lens"),
                     alt.Tooltip("score:Q", format=(".1f" if scale == "lens5" else "+.0f") if has_raw else "+.2f")],
        )
        .properties(height=max(22 * len(order), 200), width="container")
    )
    st.altair_chart(heat)

with right:
    st.subheader("Where they disagree")
    s = T.scores_on(t, date)
    for _, r in view.nlargest(3, "disagreement").iterrows():
        with st.container(border=True):
            st.markdown(f"**{r['ticker']}** · {r['sector']} · overall #{int(r['rank_overall'])} · spread {r['disagreement']:.2f}")
            for inv in INV:
                row = s[(s["ticker"] == r["ticker"]) & (s["investor"] == inv)]
                if row.empty:
                    continue
                row = row.iloc[-1]
                reason = T.md_escape(T.first_sentence(row.get("reasoning"), 160))
                st.markdown(f"- {LABEL[inv]} **{T.fmt_score(row.get('score'), scale)}**{T.stance_label(row)}: {reason}")
    st.page_link("pages/1_Ticker.py", label="Open a ticker for full reasoning →")

footer()
