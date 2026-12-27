"""ZEVO Performance Hub: entrypoint and page router.

The Scorecard is the home of the hub; QA (everything the ZEVO QA app did) is
a section inside it; Slack House Rules (lib/house_rules.py) records who
acknowledged each announcement; CSAT and Schedule Adherence are "coming soon"
sections that will feed the scorecard as they're built.

Who sees what (the pages not listed simply aren't registered for them):
  not signed in   -> Sign in only (plus the phone evaluators' own sign-in link)
  reviewer        -> every Scorecard and QA page; Roster and Settings for Weng and Kristine
  team lead       -> Team overview and Agent scorecards for their team, Team Lead Dashboard
  agent           -> My scorecard, My year-end review, My Dashboard
  Slack House Rules -> agents see their own, team leads their team, reviewers everyone
  year-end review -> Weng and Kristine write; each person sees their own once shared;
                     team leads read their team's when Settings allows
  phone evaluator -> Phone Queue and Calibration only, from their own link (unchanged)
  Weng only       -> View as (lib/viewas.py): see the hub as an agent, team lead, Erwin or Kristine, read-only
See README.md for setup and sql/schema.sql for the tables.
"""

from urllib.parse import urlparse

import streamlit as st

from lib import activity, agent_auth, auth, evaluator_auth, persist, team_lead_auth, viewas
from lib import reviews as rv
from lib import scorecard as sc

EVALUATOR_LINK_PATH = "Phone_Evaluator"  # phone evaluators' sign-in page, shared with them
OLD_LINKS = {"My_Dashboard": "Agent", "Team_Lead_Dashboard": "Team lead"}  # links people already have


def opened_from_link(path_name: str) -> bool:
    """True for the whole session if it began at that page's own address. Read
    once, on the first run, because the address changes as the page changes."""
    ss = st.session_state
    if "opened_path" not in ss:
        path = ""
        try:
            path = urlparse(st.context.url or "").path
        except Exception:
            pass
        ss["opened_path"] = path.rstrip("/").split("/")[-1]
    return ss["opened_path"] == path_name


def coming_soon(title: str, blurb: str):
    def page():
        st.markdown(f"<h1 style='margin-bottom:0'>{title}</h1>", unsafe_allow_html=True)
        st.caption("Coming soon")
        st.info(blurb + " Until then, its rating is entered monthly in Scorecard › Enter ratings.")
    page.__name__ = "soon_" + title.lower().replace(" ", "_")
    return page


persist.restore()
st.session_state["app_entry_ran"] = True  # lets the QA dashboard pages tell they were opened through this file

# ---------- pages ----------
P = st.Page
signin = P("pages/sc_signin.py", title="Sign in", icon=":material/login:", url_path="sign_in")
sc_overview = P("pages/sc_overview.py", title="Team overview", icon=":material/groups:", url_path="team_overview")
sc_my = P("pages/sc_my.py", title="My scorecard", icon=":material/insights:", url_path="my_scorecard")
sc_card = P("pages/sc_card.py", title="Agent scorecards", icon=":material/badge:", url_path="agent_scorecards")
sc_enter = P("pages/sc_enter.py", title="Enter ratings", icon=":material/edit_note:", url_path="enter_ratings")
hr_rules = P("pages/hr_rules.py", title="Slack House Rules", icon=":material/forum:", url_path="slack_house_rules")
sc_roster = P("pages/sc_roster.py", title="Roster", icon=":material/list_alt:", url_path="roster")
yr_reviews = P("pages/yr_reviews.py", title="Year-end reviews", icon=":material/workspace_premium:",
               url_path="year_end_reviews")
yr_my = P("pages/yr_my.py", title="My year-end review", icon=":material/workspace_premium:", url_path="my_year_end_review")
hub_view_as = P("pages/hub_view_as.py", title="View as", icon=":material/visibility:", url_path="view_as")
sc_settings = P("pages/sc_settings.py", title="Settings", icon=":material/settings:", url_path="settings")

qa_home = P("pages/0_Home.py", title="QA overview", icon="🏠")
weekly = P("pages/1_Weekly_QA_Batch.py", title="Weekly QA Batch", icon="📅")
qa_log = P("pages/2_QA_Log.py", title="QA Log", icon="📋")
historical = P("pages/3_Historical_Log.py", title="Historical Log", icon="🗄️")
my_dashboard = P("pages/4_My_Dashboard.py", title="My QA dashboard", icon="🙋")
questions_disputes = P("pages/5_Questions_Disputes.py", title="Questions & Disputes", icon="❓")
team_lead_dashboard = P("pages/6_Team_Lead_Dashboard.py", title="Team Lead Dashboard", icon="🧑‍💼")
phone_queue = P("pages/7_Phone_Queue.py", title="Phone Queue", icon="📞")
calibration = P("pages/8_Calibration.py", title="Calibration", icon="🎯")

coming = [
    P(coming_soon("CSAT", "CSAT will get its own section here and fill the scorecard's CSAT rating automatically."),
      title="CSAT", icon=":material/sentiment_satisfied:", url_path="csat"),
    P(coming_soon("Schedule Adherence", "Schedule Adherence will get its own section here."),
      title="Schedule Adherence", icon=":material/event_available:", url_path="schedule_adherence"),
]

reviewer = auth.current_reviewer()
lead = team_lead_auth.current_team_lead()
agent = agent_auth.current_agent()
evaluator = evaluator_auth.current_evaluator()
kwargs = {}

if reviewer:
    scorecard = [P("pages/sc_overview.py", title="Team overview", icon=":material/groups:",
                   url_path="team_overview", default=True), sc_card]
    if sc.can_enter_ratings():
        scorecard.append(sc_enter)
    scorecard.append(hr_rules)
    if sc.is_manager():
        scorecard.append(sc_roster)
    qa = [qa_home, weekly, phone_queue, calibration, qa_log, questions_disputes, historical, my_dashboard,
          team_lead_dashboard]
    year_end = ([yr_reviews] if rv.can_write() else []) + ([yr_my] if rv.self_member() else [])
    nav = {"Scorecard": scorecard, "Year-end review": year_end, "QA": qa, "Coming soon": coming}
    if not year_end:
        nav.pop("Year-end review")
    admin = ([sc_settings] if sc.is_manager() else []) + ([hub_view_as] if viewas.can_use() and not viewas.active() else [])
    if admin:
        nav["Admin"] = admin
elif evaluator:
    # Phone evaluators (e.g. the third-party evaluator) keep exactly what they had.
    evaluator_queue = P("pages/7_Phone_Queue.py", title="Phone Queue", icon="📞", default=True)
    nav = [evaluator_queue, calibration]
    if opened_from_link(EVALUATOR_LINK_PATH):
        def forward_to_queue():
            st.switch_page(evaluator_queue)
        nav.append(P(forward_to_queue, title="Phone Queue", url_path=EVALUATOR_LINK_PATH, visibility="hidden"))
elif lead or agent:
    scorecard, qa = [], []
    if lead:
        scorecard += [P("pages/sc_overview.py", title="Team overview", icon=":material/groups:",
                        url_path="team_overview", default=True), sc_card]
        if sc.can_enter_ratings():
            scorecard.append(sc_enter)
        qa.append(team_lead_dashboard)
    if agent:
        scorecard.append(P("pages/sc_my.py", title="My scorecard", icon=":material/insights:",
                           url_path="my_scorecard", default=not lead))
        qa.append(my_dashboard)
    scorecard.append(hr_rules)
    year_end = ([yr_reviews] if lead and rv.team_leads_can_view() else []) + ([yr_my] if rv.self_member() else [])
    nav = {"Scorecard": scorecard, "Year-end review": year_end, "QA": qa, "Coming soon": coming}
    if not year_end:
        nav.pop("Year-end review")
elif opened_from_link(EVALUATOR_LINK_PATH):
    # The phone evaluators' own link: only their sign-in page, no menu.
    ev_signin = P("pages/9_Phone_Evaluator_Sign_In.py", title="Phone Evaluator Sign-in", icon="📞",
                  url_path=EVALUATOR_LINK_PATH)

    def forward_to_ev_signin():
        st.switch_page(ev_signin)

    nav = [P(forward_to_ev_signin, title="Phone Evaluator Sign-in", url_path="start", default=True), ev_signin]
    kwargs = {"position": "hidden"}
else:
    # Not signed in: only the sign-in page. Old My Dashboard / Team Lead Dashboard
    # links still work: they open Sign in with the right role picked.
    home_signin = P("pages/sc_signin.py", title="Sign in", icon=":material/login:", url_path="sign_in", default=True)
    nav = [home_signin]
    for path, role in OLD_LINKS.items():
        def forward(role=role):
            st.session_state["signin_role"] = role
            st.switch_page(home_signin)
        forward.__name__ = "forward_" + path.lower()
        nav.append(P(forward, title="Sign in", url_path=path, visibility="hidden"))
    kwargs = {"position": "hidden"}

persist.flush_cookie()

# ---------- who's signed in, and one sign-out for everything ----------
if reviewer or lead or agent:
    with st.sidebar:
        roles = (["Reviewer"] if reviewer else []) + (["Team lead"] if lead else []) + (["Agent"] if agent else [])
        name = reviewer or (lead or {}).get("name") or (agent or {}).get("name")
        st.markdown(f"**{name}**  \n{' · '.join(roles)}")
        if st.button("Sign out of the hub", key="hub_sign_out", use_container_width=True):
            viewas.stop()  # sign Weng herself out, not the person she was viewing as
            activity.log("sign_out", "", None)
            activity.reset()
            persist.forget()
            for k in ("reviewer_name", "team_lead_signed_in", "agent_signed_in", "evaluator_signed_in",
                      "agent_view_as_name", "tl_view_as_name", viewas.KEY):
                st.session_state.pop(k, None)
            st.rerun()

viewas.banner()

try:
    pg = st.navigation(nav, **kwargs)
except TypeError:  # an older Streamlit without position="hidden"
    pg = st.navigation(nav)

# Starting or ending View as changes the menu: open the new menu's first page.
if st.session_state.pop(viewas.JUMP, False):
    pages = [q for group in (nav.values() if isinstance(nav, dict) else [nav]) for q in group]
    home = next((q for q in pages if getattr(q, "_default", False)), pages[0])
    st.switch_page(home)
pg.run()
