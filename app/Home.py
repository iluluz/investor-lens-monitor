"""Investor-Lens Daily Monitor: Today page (tiers per lens, tier changes, disagreements, lenses in fit).

Run from the repo root:  streamlit run app/Home.py
"""
import pandas as pd
import streamlit as st

from appdata import INV, LABEL, SHORT, T, date_picker, footer, refresh_button, setup, tier_cell, tier_chip, tier_heatmap

t = setup("Investor-Lens Daily Monitor")
date = date_picker(t)
refresh_button()
scale = t.get("score_scale", "lens5")
prev = T.prev_date(t, date)
day = T.day_scores(t, date)
if note := T.coverage_note(t, day):
    st.warning(note, icon="⚠️")

sectors = sorted(day["sector"].dropna().unique().tolist())
pick = st.sidebar.multiselect("Sectors", sectors, default=sectors)
view = day[day["sector"].isin(pick)] if pick else day
cv = T.company_view(t, date, view)

# --- headline numbers ----------------------------------------------------------------------
changes = T.tier_changes(view)
split = T.disagreements(view)
all3 = cv[cv["n_fit"] == 3]["ticker"].tolist() if len(cv) else []
c1, c2, c3, c4 = st.columns(4)
c1.metric("Fit for all three lenses", len(all3), ", ".join(all3) or "none", delta_color="off")
c2.metric("Fit for at least one lens", int((cv["n_fit"] > 0).sum()) if len(cv) else 0, f"of {len(cv)} companies", delta_color="off")
c3.metric("Tier changes", len(changes), f"since {prev}" if prev else "first scoring date", delta_color="off")
c4.metric("Fit for one lens, No for another", len(split), ", ".join(split) or "none", delta_color="off")

# --- tier changes: the daily alert, grouped by lens ----------------------------------------------
st.subheader(f"Tier changes since {prev}" if prev else "Tier changes")
if changes.empty:
    st.markdown("None." if prev else "None: first scoring date, no earlier tier to compare with.")
else:
    st.caption("TICKER previous → current tier; a veto (no score) or a flag (score kept) in brackets.")
    for col, (inv, ch) in zip(st.columns(len(INV)), T.changes_by_lens(view).items()):
        with col:
            st.markdown(f"**{LABEL[inv]}**")
            st.markdown("\n".join(f"- {T.md_escape(T.change_line(r))}" for _, r in ch.iterrows()) or "None.")

# --- tier board ------------------------------------------------------------------------------
st.subheader(f"Tier board · {T.date_label(t, date)}")
st.caption(f"Each lens sorts the companies into Fit / Watch / No, A to Z within a tier, with the lens score "
           f"({T.scale_text(scale)}). 'veto' = blocking veto, no score; ↑ / ↓ = moved tier since {prev or 'the last run'}. "
           "Tiers are verdicts, not a ranking, and not a buy list.")
board = T.tier_board(view)
for col, inv in zip(st.columns(len(INV)), INV):
    with col, st.container(border=True):
        st.markdown(f"**{LABEL[inv]}**")
        for k in T.TIERS:
            rows = board[inv][k]
            chips = " · ".join(tier_chip(r, scale) for _, r in rows.iterrows()) or "–"
            st.markdown(f"**{T.TIER_LABEL[k]}** ({len(rows)}, {T.TIER_TEXT[k]})  \n{chips}")
st.caption(T.TIER_NOTE)

# --- disagreements ---------------------------------------------------------------------------------
st.subheader("Where the lenses disagree")
st.caption("Fit for one lens and No for another. 'veto' = blocking veto, no score; 'flag' = the score is kept.")
if not split:
    st.markdown("None today.")
for tk in split:
    g = view[view["ticker"] == tk].set_index("investor")
    with st.container(border=True):
        st.markdown(f"**{tk}** · {g['sector'].iloc[0]}")
        for inv in INV:
            if inv not in g.index:
                continue
            r = g.loc[inv]
            if r["tier"] not in ("fit", "no"):
                continue
            vf = T.veto_flag(r)
            st.markdown(f"- {LABEL[inv]}: **{T.TIER_LABEL[r['tier']]}**, {T.fmt_score(r.get('score'), scale)}"
                        + (f" · {T.md_escape(vf)}" if vf else "")
                        + f"  \n  {T.md_escape(T.first_sentence(r.get('reasoning'), 180))}")
st.page_link("pages/1_Ticker.py", label="Open a company for the six subscores and evidence →")

# --- one number per company -----------------------------------------------------------------------
st.subheader("Lenses in fit, by company")
st.caption("One number per company: how many of the three lenses put it in Fit. Sorted by that number, then A to Z. "
           "Hover a cell for the tier, score, previous tier and vetoes.")
order = cv["ticker"].tolist()
tab_chart, tab_table = st.tabs(["Grid", "Table"])
with tab_chart:
    if order:
        st.altair_chart(tier_heatmap(view, order, scale))
with tab_table:
    table = pd.DataFrame({"ticker": cv["ticker"], "sector": cv["sector"], "n_fit": cv["n_fit"].astype(int),
                          **{inv: [tier_cell(a, b, scale) for a, b in zip(cv[f"tier_{inv}"], cv[f"score_{inv}"])] for inv in INV}})
    for c in ("ret_1d", "ret_1m"):
        if c in cv.columns:
            table[c] = cv[c] * 100
    cfg = {
        "ticker": st.column_config.TextColumn("Ticker"),
        "sector": st.column_config.TextColumn("Sector"),
        "n_fit": st.column_config.ProgressColumn("Lenses in fit", min_value=0, max_value=3, format="%d of 3"),
        "ret_1d": st.column_config.NumberColumn("1d %", format="%+.1f"),
        "ret_1m": st.column_config.NumberColumn("1m %", format="%+.1f"),
        **{inv: st.column_config.TextColumn(SHORT[inv], help=LABEL[inv]) for inv in INV},
    }
    st.dataframe(table, column_config=cfg, hide_index=True, height=min(36 * (len(table) + 1), 920))

footer()
