"""Settings (Weng and Kristine): who can enter scorecard ratings, and where each
metric comes from."""

import pandas as pd
import streamlit as st

from lib import ui
from lib import scorecard as sc
from lib.constants import REVIEWER_NAMES

st.set_page_config(page_title="Settings · ZEVO Performance Hub", page_icon=":material/insights:", layout="wide")
ui.inject_style()

if not sc.is_manager():
    st.error("Settings is for Weng and Kristine.")
    st.stop()

sc.page_title("Settings", "Access and metrics")

with st.container(border=True):
    st.subheader("Who can enter scorecard ratings")
    st.caption("Switch someone on and Enter ratings appears in their menu the next time a page loads.")
    current = set(sc.entry_reviewers())
    for name in REVIEWER_NAMES:
        always = name in sc.MANAGERS
        on = st.toggle(f"{name}" + (" (always on)" if always else " (reviewer)"), value=name in current,
                       disabled=always, key=f"sc_set_{name}")
        if not always and on != (name in current):
            extra = sorted((current - set(sc.MANAGERS)) | {name}) if on else sorted(current - set(sc.MANAGERS) - {name})
            err = sc.set_setting("entry_reviewers", extra)
            st.error(f"Could not save: {err}") if err else st.rerun()
    tl_on = sc.team_leads_can_enter()
    new_tl = st.toggle("Team leads (their own team only)", value=tl_on, key="sc_set_tls")
    if new_tl != tl_on:
        err = sc.set_setting("entry_team_leads", new_tl)
        st.error(f"Could not save: {err}") if err else st.rerun()

with st.container(border=True):
    st.subheader("Year-end reviews")
    st.caption("Weng and Kristine write reviews; each person sees their own once it's shared with them.")
    rv_on = bool(sc.get_settings().get("reviews_team_leads"))
    new_rv = st.toggle("Team leads can read their own team's shared reviews", value=rv_on, key="sc_set_rv_tls")
    if new_rv != rv_on:
        err = sc.set_setting("reviews_team_leads", new_rv)
        st.error(f"Could not save: {err}") if err else st.rerun()

with st.container(border=True):
    st.subheader("Scorecard metrics")
    st.caption("Each metric is entered by hand until its own section is built, then it fills in automatically.")
    src = {"qa": ("QA section, monthly average", "Automatic"), "csat": ("Entered by manager", "Section coming"),
           "tht": ("Entered by manager", "Manual"), "sched": ("Entered by manager", "Section coming"),
           "slack": (("Slack House Rules, or entered by manager", "Automatic")
                     if sc.get_settings().get("slack_auto_fill") else ("Entered by manager", "Switch on in Slack House Rules"))}
    st.dataframe(pd.DataFrame([{"Metric": m["name"], "Weight": f"{m['w']}%", "Source": src[m["k"]][0],
                                "Status": src[m["k"]][1]} for m in sc.METRICS]),
                 hide_index=True, use_container_width=True)
    st.caption(f"Passing score {sc.PASSING:.0f}%. The quarterly rollup averages fully scored months. "
               "To change weights or the passing score, edit METRICS and PASSING in lib/scorecard.py.")
