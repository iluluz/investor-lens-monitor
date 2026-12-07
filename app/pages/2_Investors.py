"""Investor lenses compared: each lens's tier lists, its vetoes and flags, and how often the lenses agree on a tier."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import streamlit as st  # noqa: E402

from appdata import INV, LABEL, SHORT, T, date_picker, footer, setup, stop_page, tier_chip  # noqa: E402

t = setup("Investor lenses")
date = date_picker(t, key="date_inv")
scale = t.get("score_scale", "lens5")
day = T.day_scores(t, date)
if day.empty:
    st.info("No scores for this date.")
    stop_page()

st.caption(f"Tier lists per lens for {T.date_label(t, date)}, A to Z with the lens score ({T.scale_text(scale)}). "
           "Each lens is an AI simulation inspired by the investor's public principles, not their view.")

board = T.tier_board(day)
for col, inv in zip(st.columns(len(INV)), INV):
    with col:
        st.subheader(LABEL[inv])
        for k in T.TIERS:
            rows = board[inv][k]
            st.markdown(f"**{T.TIER_LABEL[k]}** ({len(rows)}, {T.TIER_TEXT[k]})")
            st.markdown(" · ".join(tier_chip(r, scale) for _, r in rows.iterrows()) or "–")
        lens_rows = day[day["investor"] == inv]
        split = [T.veto_split(r) for _, r in lens_rows.iterrows()]
        tickers = lens_rows["ticker"].tolist()
        for title, idx in (("Vetoes (no score)", 0), ("Flags (score kept)", 1)):
            hits: dict = {}
            for tk, parts in zip(tickers, split):
                for v in parts[idx]:
                    hits.setdefault(v, []).append(tk)
            if hits:
                st.markdown(f"**{title}**")
                st.markdown("\n".join(f"- {T.md_escape(v)}: {', '.join(sorted(tks))}"
                                      for v, tks in sorted(hits.items(), key=lambda kv: (-len(kv[1]), kv[0]))))

st.divider()
left, right = st.columns(2)
with left:
    st.subheader("How often the lenses agree")
    st.caption("Share of companies the two lenses put in the same tier on this date (100% = identical tiers).")
    agree = (T.agreement(day) * 100).round(0).rename(index=SHORT, columns=SHORT)
    st.dataframe(agree, column_config={SHORT[i]: st.column_config.NumberColumn(SHORT[i], format="%d%%") for i in INV})
    wide = day.groupby(["ticker", "investor"])["tier"].first().unstack("investor").reindex(columns=INV)
    same3 = int((wide.nunique(axis=1) == 1).sum())
    st.caption(f"Same tier in all three lenses: {same3} of {len(wide)} companies.")
with right:
    st.subheader("Fit for only one lens")
    st.caption("Fit for this lens and not Fit for either of the other two.")
    fit = {i: set(board[i]["fit"]["ticker"]) for i in INV}
    for inv in INV:
        others = set().union(*[fit[o] for o in INV if o != inv])
        uniq = sorted(fit[inv] - others)
        st.markdown(f"- **{LABEL[inv]}**: {', '.join(uniq) if uniq else 'none'}")

footer()
