"""Daily report: shows reports/YYYY-MM-DD.md, or renders one on the fly."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import streamlit as st  # noqa: E402

from appdata import T, footer, setup  # noqa: E402
from src.report.daily_report import render_report  # noqa: E402

t = setup("Daily report")

files = sorted(T.REPORTS_DIR.glob("*.md"), reverse=True) if T.REPORTS_DIR.exists() else []
options = [f.stem for f in files]
dates = list(reversed(T.ranking_dates(t)))
choice = st.sidebar.selectbox("Report date", options or dates, index=0)

path = T.REPORTS_DIR / f"{choice}.md"
if path.exists():
    md = path.read_text(encoding="utf-8")
    st.caption(f"Saved report: reports/{choice}.md")
else:
    _, md = render_report(t, choice)
    st.caption("Rendered live (no saved file for this date yet).")

st.download_button("Download .md", md, file_name=f"investor-lens-{choice}.md")
st.markdown(md)
footer()
