"""Daily report: shows a saved reports/[mock/]YYYY-MM-DD.md, or renders one on the fly for any ranking date."""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import streamlit as st  # noqa: E402

from appdata import T, footer, setup  # noqa: E402
from src.report.daily_report import render_report  # noqa: E402

t = setup("Daily report")

rdir = T.reports_dir(t)  # reports/mock/ while scores are mock, reports/ for real ones
saved = {f.stem for f in rdir.glob("*.md") if re.fullmatch(r"\d{4}-\d{2}-\d{2}", f.stem)} if rdir.exists() else set()
dates = sorted(saved | set(T.ranking_dates(t)), reverse=True)  # saved reports AND every ranking date
choice = st.sidebar.selectbox("Report date", dates, index=0,
                              format_func=lambda d: f"{d} (saved)" if d in saved else d)

path = rdir / f"{choice}.md"
if path.exists():
    md = path.read_text(encoding="utf-8")
    shown = path.relative_to(T.ROOT).as_posix() if path.is_relative_to(T.ROOT) else str(path)
    st.caption(f"Saved report: {shown}")
else:
    _, md = render_report(t, choice)
    st.caption("Rendered live (no saved file for this date yet).")

st.download_button("Download .md", md, file_name=f"investor-lens-{choice}.md")
st.markdown(md)
footer()
