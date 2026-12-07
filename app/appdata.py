"""Shared helpers for every Streamlit page: cached data, date picker, banners."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

from src.report import tables as T  # noqa: E402

INV = T.INVESTORS
NAMES = T.INVESTOR_NAMES
LABEL = T.LENS_LABEL   # "Buffett lens (AI simulation)": headings, prose, legends
SHORT = T.LENS_SHORT   # "Buffett lens": table headers and chart axes


@st.cache_data(ttl=600, show_spinner="Loading data…")
def load() -> dict:
    return T.load_tables()


def stop_page() -> None:
    """End the page early, but never without the full disclaimer."""
    footer()
    st.stop()


def setup(title: str) -> dict:
    """Page config + data + top banner. Call first on every page."""
    st.set_page_config(page_title=f"{title} · Investor-Lens", page_icon="🔭", layout="wide")
    t = load()
    if t.get("ranking") is None or t["ranking"].empty:
        st.title(title)
        st.caption(T.SHORT_DISCLAIMER)
        st.error(
            "No ranking data found. Run `python scripts/make_fixture.py` for mock data, "
            f"or check the paths in src/report/tables.py (source = {t.get('source', T.SOURCE)})."
        )
        stop_page()
    st.title(title)
    level, text = T.score_status(t)
    {"mock": lambda: st.warning(text, icon="🟡"), "stub": lambda: st.info(text, icon="🟠"),
     "live": lambda: st.success(text, icon="🟢")}[level]()
    st.caption(T.SHORT_DISCLAIMER)
    return t


@st.cache_data(show_spinner=False)
def cards() -> dict:
    return T.load_cards()


def date_picker(t: dict, key: str = "date") -> str:
    dates = list(reversed(T.ranking_dates(t)))  # newest first
    return st.sidebar.selectbox("Ranking date", dates, index=0, key=key)


def refresh_button() -> None:
    if st.sidebar.button("Reload data"):
        load.clear()
        st.rerun()


def footer() -> None:
    st.divider()
    st.caption(T.DISCLAIMER)


def tier_alerts(t: dict, date: str) -> None:
    """Tier changes for `date` (prev_tier → tier), for the Home page. Call: tier_alerts(t, date)."""
    if not T.has_tiers(t):
        return
    prev = T.prev_scored_date(t, date)
    st.subheader("Tier changes" + (f" since {prev}" if prev else ""))
    if prev is None:
        st.caption("First scored date: no earlier tiers to compare with yet.")
        return
    ch = T.tier_changes(t, date)
    if ch.empty:
        st.caption("No tier changes: every stock stayed in the same tier for every lens.")
        return
    icon = {"fit": "🟢", "watch": "🟠", "no": "⚪"}
    for _, r in ch.iterrows():
        st.markdown(f"{icon.get(r['tier'], '•')} " + T.md_escape(T.tier_change_text(r)))
    st.caption(f"A stock changes tier only when its score passes the line by {T.TIER_BUFFER}.")
