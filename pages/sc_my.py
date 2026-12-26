"""Scorecard · My scorecard: the signed-in agent's own scorecard."""

import streamlit as st

from lib import scorecard as sc
from lib import ui

st.set_page_config(page_title="My scorecard · ZEVO Performance Hub", page_icon=":material/insights:", layout="wide")
ui.inject_style()
sc.inject_css()

top_l, top_r = st.columns([3, 2])
with top_l:
    sc.page_title("My scorecard", "Zevo Customer Support Scorecard")
with top_r:
    month = sc.month_picker("my")

me = sc.own_member()
if not me:
    st.info("We couldn't find your scorecard yet. Ask Kristine or Weng to add you to the scorecard roster.")
    st.stop()

sc.render_scorecard(me, month)
st.page_link("pages/4_My_Dashboard.py", label="Open my QA dashboard", icon=":material/fact_check:")
