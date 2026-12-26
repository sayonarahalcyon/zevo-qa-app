"""Year-end review · My year-end review: the signed-in person's own review,
once their reviewer shares it. They add comments and sign off here."""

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
mine = [r for r in rv.list_reviews() if me and r["roster_id"] == me["id"] and r.get("status") in rv.VISIBLE_TO_EMPLOYEE]
years = sorted({int(r["year"]) for r in mine}, reverse=True) or [date.today().year]

top_l, top_r = st.columns([3, 1])
with top_l:
    sc.page_title("My year-end review", "Performance review")
with top_r:
    year = st.selectbox("Review year", years, key="yr_my_year")

if not me:
    st.info("We couldn't find you on the roster yet. Ask Kristine or Weng to add you.")
    st.stop()
review = next((r for r in mine if int(r["year"]) == int(year)), None)
if not review:
    st.info(f"Your {year} review hasn't been shared with you yet. You'll find it here once your reviewer shares it.")
    st.stop()

st.caption(f"Status: {rv.STATUS_LABEL[review['status']]}")
rv.render_employee_panel(me, review, year)
