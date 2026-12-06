"""Investor lenses compared: each lens's top and bottom names, and how much the lenses agree."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from appdata import INV, NAMES, T, date_picker, footer, setup  # noqa: E402

t = setup("Investor lenses")
date = date_picker(t, key="date_inv")
s = T.scores_on(t, date)
if s.empty:
    st.info("No scores for this date.")
    st.stop()

st.caption("Raw scores (-100 to +100) from each investor agent for the selected date.")

cols = st.columns(len(INV))
tops = {}
for col, inv in zip(cols, INV):
    g = s[s["investor"] == inv].sort_values("score", ascending=False)
    tops[inv] = set(g.head(5)["ticker"])
    with col:
        st.subheader(NAMES[inv])
        st.markdown("**Highest**")
        for _, r in g.head(5).iterrows():
            st.markdown(f"- **{r['ticker']}** {int(r['score']):+d}: {T.first_sentence(r.get('reasoning'), 110)}")
        st.markdown("**Lowest**")
        for _, r in g.tail(5).iloc[::-1].iterrows():
            st.markdown(f"- **{r['ticker']}** {int(r['score']):+d}: {T.first_sentence(r.get('reasoning'), 110)}")

st.divider()
left, right = st.columns(2)
with left:
    st.subheader("How much the lenses agree")
    st.caption("Correlation of the three investors' scores across the universe on this date (1 = identical ranking).")
    pv = T.raw_pivot(t, date)
    corr = pv.corr().rename(index=NAMES, columns=NAMES).round(2)
    st.dataframe(corr)
with right:
    st.subheader("Picks only one lens likes")
    st.caption("In this investor's top 5 but not in either other investor's top 5.")
    for inv in INV:
        others = set().union(*[tops[o] for o in INV if o != inv])
        uniq = sorted(tops[inv] - others)
        st.markdown(f"- **{NAMES[inv]}**: {', '.join(uniq) if uniq else 'none'}")

footer()
