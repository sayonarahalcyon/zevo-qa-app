"""Sign in: the hub's one front door.

Reuses each existing sign-in (lib/agent_auth, lib/team_lead_auth, lib/auth) so
passwords, hashing and the sign-in log work exactly as before. app.py shows this
page alone until someone is signed in. Phone evaluators are not offered here:
they keep signing in from their own Phone_Evaluator link, which goes straight
to the Phone Queue and Calibration.
"""

import streamlit as st

from lib import agent_auth, auth, team_lead_auth, ui

st.set_page_config(page_title="Sign in · ZEVO Performance Hub", page_icon=":material/insights:", layout="wide")
ui.inject_style()

ROLES = ["Agent", "Team lead", "Reviewer"]

left, mid, right = st.columns([1, 2, 1])
with mid:
    st.markdown("<h1 style='margin-bottom:0'>ZEVO Performance Hub</h1>", unsafe_allow_html=True)
    st.caption("Your monthly scorecard and QA evaluations, in one place. CSAT, Schedule Adherence and "
               "Slack House Rules are coming soon.")
    st.write("")
    with st.container(border=True):
        default = st.session_state.pop("signin_role", None)
        if default in ROLES:
            st.session_state["hub_signin_role"] = default
        role = st.radio("I am a", ROLES, horizontal=True, key="hub_signin_role")
        st.divider()
        if role == "Agent":
            agent_auth.render_sign_in()
            st.caption("Same password as your QA My Dashboard.")
        elif role == "Team lead":
            team_lead_auth.render_sign_in()
            st.caption("Same password as your Team Lead Dashboard.")
        else:
            auth.render_auth(st)
    st.caption("Forgot your password? Ask Kristine or Weng to reset it.")
