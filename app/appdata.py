"""Shared helpers for every Streamlit page: cached data, date picker, banners, tier colours and charts."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import altair as alt  # noqa: E402
import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from src.report import tables as T  # noqa: E402

INV = T.INVESTORS
NAMES = T.INVESTOR_NAMES
LABEL = T.LENS_LABEL   # "Buffett lens (AI simulation)": headings, prose, legends
SHORT = T.LENS_SHORT   # "Buffett lens": table headers and chart axes

# --- colours (dataviz method; validated with scripts/validate_palette.py on Streamlit's surfaces) -----------
# Tiers are ordinal: one blue ramp, darker = closer to Fit on the light theme; the anchor flips on dark.
# Ordinal checks pass in both modes (monotone L, gaps >= 0.06, light end 2.06:1 on #ffffff, 2.70:1 on #0e1117).
_RAMP = {"pale": "#84b9f3", "mid": "#338ced", "deep": "#1757ac"}
_INK = {"#84b9f3": "#0b0b0b", "#338ced": "#0b0b0b", "#1757ac": "#ffffff"}  # 9.6:1, 5.7:1, 7.0:1
# Lenses are entities: categorical slots 1-3, fixed per lens on every page (all-pairs CVD >= 12.6 both modes).
_LENS = {"light": {"buffett": "#257de0", "munger": "#f47230", "duan": "#00b894"},
         "dark": {"buffett": "#338ced", "munger": "#e76624", "duan": "#00a888"}}
_CHROME = {"light": {"surface": "#ffffff", "ink2": "#666666"}, "dark": {"surface": "#0e1117", "ink2": "#9c9c9c"}}


def theme() -> str:
    try:
        return "dark" if getattr(st.context.theme, "type", None) == "dark" else "light"
    except Exception:  # noqa: BLE001 - AppTest / first load: no theme info yet
        return "light"


def tier_colors() -> dict:
    r = _RAMP
    return ({"fit": r["pale"], "watch": r["mid"], "no": r["deep"]} if theme() == "dark"
            else {"fit": r["deep"], "watch": r["mid"], "no": r["pale"]})


def lens_colors() -> dict:
    return _LENS[theme()]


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
    if not T.score_dates(t):
        st.title(title)
        st.caption(T.SHORT_DISCLAIMER)
        st.error(t.get("format_error") or (
            "No scores found. Run `python scripts/make_fixture.py` for mock data, or check "
            f"{T.SCORE_PATHS.get(t.get('source', T.SOURCE), {}).get('scores')} (source = {t.get('source', T.SOURCE)})."))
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
    dates = list(reversed(T.score_dates(t)))  # newest first
    choice = st.sidebar.selectbox("Scoring date", dates, index=0, key=key, format_func=lambda d: T.date_label(t, d))
    if note := T.dates_note(t):
        st.sidebar.caption(note)
    return choice


def refresh_button() -> None:
    if st.sidebar.button("Reload data"):
        load.clear()
        st.rerun()


def footer() -> None:
    st.divider()
    st.caption(T.DISCLAIMER)


# --- shared display bits -----------------------------------------------------------------------------------
def tier_chip(r, scale: str) -> str:
    """'**MCO** 4.0 ↑' for a tier list; 'veto' when a blocking veto left no score."""
    s = "veto" if T._na(r.get("score")) else T.fmt_score(r["score"], scale)
    arrow = ""
    if bool(r.get("tier_changed")) and r.get("tier") in T.TIERS and r.get("prev_tier") in T.TIERS:
        arrow = " ↑" if T.TIERS.index(r["tier"]) < T.TIERS.index(r["prev_tier"]) else " ↓"
    return f"**{r['ticker']}** {s}{arrow}"


def tier_cell(tier, score, scale: str) -> str:
    if T._na(tier):
        return "–"
    return f"{T.TIER_LABEL.get(tier, tier)} {'veto' if T._na(score) else T.fmt_score(score, scale)}"


def tier_heatmap(day: pd.DataFrame, order: list[str], scale: str) -> alt.Chart:
    """Company x lens grid: fill = tier (ordinal blue ramp), text = lens score, hover = tier, score, vetoes."""
    colors = tier_colors()
    d = day[day["ticker"].isin(order)].copy()
    d["lens"] = d["investor"].map(SHORT)
    d["tier_label"] = d["tier"].map(T.TIER_LABEL)
    d["score_txt"] = d["score"].map(lambda v: "veto" if T._na(v) else T.fmt_score(v, scale))
    d["ink"] = d["tier"].map(lambda k: _INK[colors[k]] if k in colors else "#0b0b0b")
    d["veto_txt"] = d.apply(lambda r: T.veto_flag(r) or "none", axis=1) if len(d) else "none"  # veto only if no score
    d["prev"] = d["prev_tier"].map(lambda v: T.TIER_LABEL.get(v, "–") if not T._na(v) else "–") if "prev_tier" in d.columns else "–"
    x = alt.X("lens:N", title=None, sort=[SHORT[i] for i in INV], scale=alt.Scale(paddingInner=0.08),
              axis=alt.Axis(orient="top", labelAngle=0, ticks=False, domain=False))
    y = alt.Y("ticker:N", title=None, sort=order, scale=alt.Scale(paddingInner=0.08), axis=alt.Axis(ticks=False, domain=False))
    tip = [alt.Tooltip("ticker:N", title="Company"), alt.Tooltip("lens:N", title="Lens (AI simulation)"),
           alt.Tooltip("tier_label:N", title="Tier"), alt.Tooltip("score_txt:N", title="Score"),
           alt.Tooltip("prev:N", title="Previous tier"), alt.Tooltip("veto_txt:N", title="Veto / flag")]
    rect = alt.Chart(d).mark_rect(cornerRadius=3).encode(
        x=x, y=y, tooltip=tip,
        color=alt.Color("tier_label:N", title="Tier", sort=[T.TIER_LABEL[k] for k in T.TIERS],
                        scale=alt.Scale(domain=[T.TIER_LABEL[k] for k in T.TIERS], range=[colors[k] for k in T.TIERS]),
                        legend=alt.Legend(orient="top", direction="horizontal")))
    text = alt.Chart(d).mark_text(fontSize=12).encode(x=x, y=y, text="score_txt:N", tooltip=tip,
                                                      color=alt.Color("ink:N", scale=None, legend=None))
    return (rect + text).properties(height=max(26 * len(order), 160), width="container")


def score_history(hist: pd.DataFrame, scale: str) -> alt.Chart:
    """Lens score over the scoring dates: one 2px line per lens (fixed colours), 8px points, direct labels in
    text ink, dashed reference lines at the Watch and Fit thresholds. A veto (null score) breaks the line."""
    lc, chrome = lens_colors(), _CHROME[theme()]
    h = hist.sort_values("date").copy()
    h["lens"] = h["investor"].map(SHORT)
    h["when"] = pd.to_datetime(h["date"])
    h["tier_label"] = h["tier"].map(lambda k: T.TIER_LABEL.get(k, "–"))
    h["score_txt"] = h["score"].map(lambda v: T.fmt_score(v, scale))
    h["seg"] = h.groupby("investor")["score"].transform(lambda s: s.isna().cumsum())  # new segment after a veto
    ok = h.dropna(subset=["score"])
    lo, hi = T.SCALES[scale]
    color = alt.Color("lens:N", title="Lens (AI simulation)", sort=[SHORT[i] for i in INV],
                      scale=alt.Scale(domain=[SHORT[i] for i in INV], range=[lc[i] for i in INV]),
                      legend=alt.Legend(orient="top", direction="horizontal"))
    x = alt.X("when:T", title=None, axis=alt.Axis(format="%b %d", grid=False))
    y = alt.Y("score:Q", title=f"Lens score ({T.scale_text(scale)})", scale=alt.Scale(domain=[lo, hi]),
              axis=alt.Axis(tickCount=5))
    tip = [alt.Tooltip("date:N", title="Date"), alt.Tooltip("lens:N", title="Lens"),
           alt.Tooltip("score_txt:N", title="Score"), alt.Tooltip("tier_label:N", title="Tier")]
    lines = alt.Chart(ok).mark_line(strokeWidth=2).encode(x=x, y=y, color=color, detail="seg:N")
    points = alt.Chart(ok).mark_point(filled=True, size=64, strokeWidth=2, stroke=chrome["surface"], opacity=1).encode(
        x=x, y=y, color=color, tooltip=tip)
    last = ok.sort_values("when").groupby("investor").tail(1).copy()
    last["dy"] = last["investor"].map({"buffett": -10, "munger": 0, "duan": 10})
    labels = alt.Chart(last).mark_text(align="left", dx=8, fontSize=11, color=chrome["ink2"]).encode(
        x=x, y=y, text="lens:N", yOffset=alt.YOffset("dy:Q", scale=None))
    if scale == "lens5":
        refs = pd.DataFrame({"y": [T.TIER_WATCH, T.TIER_FIT], "txt": [f"Watch ≥ {T.TIER_WATCH}", f"Fit ≥ {T.TIER_FIT}"]})
        rules = alt.Chart(refs).mark_rule(strokeDash=[4, 4], strokeWidth=1, color=chrome["ink2"]).encode(y="y:Q")
        rule_txt = alt.Chart(refs).mark_text(align="left", baseline="bottom", dx=2, dy=-2, fontSize=10,
                                             color=chrome["ink2"]).encode(y="y:Q", text="txt:N", x=alt.value(0))
        layers = [rules, rule_txt, lines, points, labels]
    else:
        layers = [lines, points, labels]
    return alt.layer(*layers).properties(height=280, width="container")
