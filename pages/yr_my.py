"""Year-end review · My year-end review: the signed-in person's own review.

Before the reviewer shares it, this is where they fill in and submit their
self-review (open to everyone for the current year). Once shared, they read the
final review, add comments and sign off."""

from datetime import date

import streamlit as st

from lib import reviews as rv
from lib import scorecard as sc
from lib import ui

st.set_page_config(page_title="My year-end review · ZEVO Performance Hub", page_icon=":material/insights:",
                   layout="wide")
ui.inject_style()
sc.inject_css()
rv.inject_css()

me = rv.self_member()
this_year = date.today().year
mine = [r for r in rv.list_reviews() if me and r["roster_id"] == me["id"]]
years = sorted({int(r["year"]) for r in mine} | {this_year}, reverse=True)

top_l, top_r = st.columns([3, 1])
with top_l:
    sc.page_title("My year-end review", "Performance review")
with top_r:
    year = st.selectbox("Review year", years, key="yr_my_year")

if not me:
    st.info("We couldn't find you on the roster yet. Ask Kristine or Weng to add you.")
    st.stop()
review = next((r for r in mine if int(r["year"]) == int(year)), None)
status = (review or {}).get("status")
self_state = rv.self_status(review)

# ---------- final review shared: read it, comment, sign ----------
if review and status in rv.VISIBLE_TO_EMPLOYEE:
    st.caption(f"Status: {rv.STATUS_LABEL[status]}")
    rv.render_employee_panel(me, review, year)
    st.stop()

# ---------- before it's shared: the self-review ----------
st.markdown(f"**Step 1: your self-review** &nbsp; Status: **{rv.SELF_LABEL[self_state]}**")
st.caption("Step 2: your reviewer writes their review beside yours and shares it with you here. "
           "Step 3: you add comments and sign off.")
if self_state == "submitted":
    st.success("You've submitted your self-review. Your reviewer will share the final review here. "
               "If you need to change something, ask them to send it back to you.")
    rv.render_self(me, review, year)
elif year != this_year:
    st.info(f"The {year} self-review is closed.")
else:
    rv.render_self_form(me, review, year)
