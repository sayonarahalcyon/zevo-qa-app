"""Scorecard · Agent scorecards: any visible roster member's full scorecard."""

import streamlit as st

from lib import scorecard as sc
from lib import ui

st.set_page_config(page_title="Agent scorecards · ZEVO Performance Hub", page_icon=":material/insights:", layout="wide")
ui.inject_style()
sc.inject_css()

top_l, top_r = st.columns([3, 2])
with top_l:
    sc.page_title("Agent scorecards")
with top_r:
    month = sc.month_picker("card")

roster = sorted(sc.visible_roster(), key=lambda m: m["name"].lower())
if not roster:
    st.info("No agents to show yet.")
    st.stop()

labels = {m["id"]: m["name"] + ("" if m.get("active", True) else " (inactive)") for m in roster}
pick = st.selectbox("Agent", list(labels), format_func=lambda i: labels[i], key="sc_card_agent")
sc.render_scorecard(next(m for m in roster if m["id"] == pick), month)
