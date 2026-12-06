"""Investor lenses compared: each lens's top and bottom names, and how much the lenses agree."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from appdata import INV, LABEL, SHORT, T, date_picker, footer, setup, stop_page  # noqa: E402

t = setup("Investor lenses")
date = date_picker(t, key="date_inv")
s = T.scores_on(t, date)
if s.empty:
    st.info("No scores for this date.")
    stop_page()
scale = t.get("score_scale", "pm100")
s = s.assign(score=pd.to_numeric(s["score"], errors="coerce"))

st.caption(f"Raw lens scores ({T.scale_text(scale)}) for the selected date. "
           "Each lens is an AI simulation inspired by the investor's public principles, not their view.")


def line(r) -> str:
    return (f"- **{r['ticker']}** {T.fmt_score(r['score'], scale)}: "
            f"{T.md_escape(T.first_sentence(r.get('reasoning'), 110))}")


cols = st.columns(len(INV))
tops = {}
for col, inv in zip(cols, INV):
    g = s[s["investor"] == inv]
    scored = g.dropna(subset=["score"]).sort_values("score", ascending=False)
    vetoed = sorted(g[g["score"].isna()]["ticker"])
    tops[inv] = set(scored.head(5)["ticker"])
    with col:
        st.subheader(LABEL[inv])
        st.markdown("**Highest**")
        for _, r in scored.head(5).iterrows():
            st.markdown(line(r))
        st.markdown("**Lowest**")
        for _, r in scored.tail(5).iloc[::-1].iterrows():
            st.markdown(line(r))
        if vetoed:
            st.markdown(f"**{T.NO_SCORE.capitalize()}:** {', '.join(vetoed)}")

st.divider()
left, right = st.columns(2)
with left:
    st.subheader("How much the lenses agree")
    st.caption("Correlation of the three lenses' scores across the universe on this date (1 = identical ranking).")
    pv = T.raw_pivot(t, date)
    corr = pv.corr().rename(index=SHORT, columns=SHORT).round(2)
    st.dataframe(corr)
with right:
    st.subheader("Picks only one lens likes")
    st.caption("In this lens's top 5 but not in either other lens's top 5.")
    for inv in INV:
        others = set().union(*[tops[o] for o in INV if o != inv])
        uniq = sorted(tops[inv] - others)
        st.markdown(f"- **{LABEL[inv]}**: {', '.join(uniq) if uniq else 'none'}")

footer()
