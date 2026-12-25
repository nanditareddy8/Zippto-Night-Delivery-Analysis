"""Zippto Night Owl dashboard.  Run from the repo root:  streamlit run app/streamlit_app.py"""
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))
st.set_page_config(page_title="Zippto Night Owl", page_icon=str(Path(__file__).resolve().parent / "assets" / "owl.svg"), layout="wide", initial_sidebar_state="collapsed")

PAGES = [("summary", "Summary"), ("explore", "Explore"), ("margin", "Margin"), ("experiment", "Experiment"),
         ("forecast", "Forecast"), ("answers", "Answer Table"), ("data", "Data"), ("ask", "Ask")]
pages = [st.Page(f"views/{f}.py", title=t, url_path=f, default=f == "summary") for f, t in PAGES]
tab = st.navigation(pages, position="top")

# The placeholder shows only when you arrive on a tab, not each time a filter changes.
from ui import brand, phone_nav, skeleton  # noqa: E402

brand()
phone_nav(pages, tab)
cover = st.empty()
if st.session_state.get("_tab") != tab.title:
    st.session_state["_tab"] = tab.title
    cover.html(skeleton(tab.title))
try:
    tab.run()
finally:
    cover.empty()
