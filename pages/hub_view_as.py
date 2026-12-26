"""Admin · View as (Weng only): open the hub as an agent, a team lead, Erwin or
Kristine, read-only. See lib/viewas.py for what's blocked while it's on."""

import streamlit as st

from lib import db, ui, viewas
from lib import scorecard as sc

st.set_page_config(page_title="View as · ZEVO Performance Hub", page_icon=":material/insights:", layout="wide")
ui.inject_style()

if not viewas.can_use():
    st.error("View as is only for Weng.")
    st.stop()

sc.page_title("View as", "See the hub the way someone else sees it. Only you have this page.")
st.caption("Everything is read-only while you're viewing as someone: nothing you click is saved, nothing is "
           "posted to Slack, and nothing is added to the sign-in activity log under their name. "
           "Use Back to Weng in the sidebar to return. Reloading the page also brings you back.")

with st.container(border=True):
    role = st.radio("View as", ["Agent", "Team lead", "Erwin", "Kristine"], horizontal=True, key="va_role")
    if role == "Agent":
        qa_agents = db.list_agents()
        people = []
        for m in sc.list_roster():
            if not m.get("active", True):
                continue
            q = sc.qa_identity(m, qa_agents)
            if q:
                people.append({"id": q["id"], "name": q["name"]})
        people = sorted({p["id"]: p for p in people}.values(), key=lambda p: p["name"].lower())
        if not people:
            st.info("No agents with a QA account on the roster.")
            st.stop()
        pick = st.selectbox("Agent", people, format_func=lambda p: p["name"], key="va_agent")
        go = st.button(f"View as {pick['name']}", type="primary", key="va_go_agent")
        if go:
            viewas.start("agent", pick)
            st.rerun()
    elif role == "Team lead":
        leads = sorted(db.list_team_leads(), key=lambda t: (t.get("name") or "").lower())
        if not leads:
            st.info("No team leads in the QA app.")
            st.stop()
        pick = st.selectbox("Team lead", leads, format_func=lambda t: t["name"], key="va_lead")
        if st.button(f"View as {pick['name']}", type="primary", key="va_go_lead"):
            viewas.start("team_lead", {"id": pick["id"], "name": pick["name"]})
            st.rerun()
    else:
        name = {"Erwin": "Erwin Bagnol", "Kristine": "Kristine Lariosa"}[role]
        st.caption(f"Opens the hub as {name} signed in as a reviewer.")
        if st.button(f"View as {name}", type="primary", key=f"va_go_{role}"):
            viewas.start("reviewer", name)
            st.rerun()
