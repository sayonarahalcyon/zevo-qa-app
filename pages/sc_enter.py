"""Scorecard · Enter ratings: the four monthly ratings that don't have their own
section yet (CSAT, Ticket Handling Time, Schedule Adherence, Slack House Rules),
plus an optional QA override. Who may use it is set in Settings; app.py only
lists this page for them, and the check is repeated here."""

import streamlit as st

from lib import house_rules
from lib import scorecard as sc
from lib import ui

st.set_page_config(page_title="Enter ratings · ZEVO Performance Hub", page_icon=":material/insights:", layout="wide")
ui.inject_style()
sc.inject_css()

if not sc.can_enter_ratings():
    st.error("You don't have access to enter ratings. Weng or Kristine can turn it on in Settings.")
    st.stop()

top_l, top_r = st.columns([3, 2])
with top_l:
    sc.page_title("Enter ratings", "CSAT, Ticket Handling Time, Schedule Adherence and Slack House Rules")
with top_r:
    month = sc.month_picker("enter")

who = sc.signed_in()
author = who["reviewer"] or (who["team_lead"] or {}).get("name") or ""
roster = sorted([m for m in sc.visible_roster() if m.get("active", True)], key=lambda m: m["name"].lower())
if not roster:
    st.info("No agents to rate yet.")
    st.stop()

scores = sc.score_map()
done = sum(1 for m in roster if sc.overall(sc.effective(m, month, scores)) is not None)
st.progress(done / len(roster), text=f"{done} of {len(roster)} fully scored for {sc.month_label(month)}")

names = {m["id"]: m["name"] for m in roster}
rid = st.selectbox("Agent", list(names), format_func=lambda i: names[i], key="sc_enter_agent")
member = next(m for m in roster if m["id"] == rid)
rec = scores.get((rid, month))
auto, n = sc.qa_auto(member, month)
st.info(f"QA from the QA section: **{sc.fmt(auto)}** from {n} audit{'s' if n != 1 else ''}."
        if auto is not None else "No QA audits for this agent this month.")

slack_auto = None
if sc.get_settings().get("slack_auto_fill"):
    slack_auto, _ = house_rules.auto_slack(rid, month, sc.get_settings())
if slack_auto is not None:
    st.info(f"Slack House Rules figure: **{sc.fmt(slack_auto)}**. Leave the Slack box blank to use it.")

fkey = f"{rid}_{month}"
with st.form(f"sc_entry_{fkey}"):
    vals = {}
    cols = st.columns(len(sc.METRICS))
    for col, m in zip(cols, sc.METRICS):
        default = float(rec[m["k"]]) if rec and rec.get(m["k"]) is not None else None
        label = "QA override (optional)" if m["k"] == "qa" else f"{m['name']} ({m['w']}%)"
        vals[m["k"]] = col.number_input(
            label, min_value=0.0, max_value=100.0, value=default, step=0.1, format="%.2f",
            placeholder="0 to 100", key=f"sc_in_{m['k']}_{fkey}",
            help="Leave blank to use the QA section's average." if m["k"] == "qa"
            else "Leave blank to use the Slack House Rules figure." if m["k"] == "slack" and slack_auto is not None
            else None,
        )
    imported_val = None
    if rec and rec.get("overall_imported") is not None:
        imported_val = st.number_input(
            f"Overall score imported from {rec.get('source') or 'an older sheet'}", min_value=0.0, max_value=100.0,
            value=float(rec["overall_imported"]), step=0.01, format="%.2f", key=f"sc_in_imp_{fkey}",
            help="Used as this month's overall until all five ratings are filled in.")
    notes = st.text_area("Notes (optional)", value=(rec or {}).get("notes") or "", key=f"sc_notes_{fkey}")
    saved = st.form_submit_button("Save ratings", type="primary")

if saved:
    missing = [m["name"] for m in sc.MANUAL_METRICS if vals[m["k"]] is None
               and not (m["k"] == "slack" and slack_auto is not None)]
    if imported_val is not None:
        missing = []  # imported months: the sheet didn't record every rating
    if missing:
        st.error("Enter a rating between 0 and 100 for: " + ", ".join(missing) + ".")
    else:
        extra = {"overall_imported": imported_val} if imported_val is not None else {}
        err = sc.upsert_score({"roster_id": rid, "month": month, **vals, **extra, "notes": notes.strip(),
                               "weights": sc.DEFAULT_WEIGHTS, "updated_by": author, "updated_at": sc._now()})
        if err:
            st.error(f"Could not save: {err}")
        else:
            st.toast(f"Saved {sc.month_label(month)} ratings for {member['name']}")
            st.rerun()

if rec:
    ef = sc.effective(member, month, scores)
    st.markdown(f"**Saved overall score:** {sc.fmt(sc.overall(ef))} &nbsp; {sc.chip(sc.overall(ef), ef)}",
                unsafe_allow_html=True)
    if rec.get("updated_by"):
        st.caption(f"Last saved by {rec['updated_by']}.")
    with st.expander("Delete this month's ratings"):
        st.write(f"Delete {member['name']}'s {sc.month_label(month)} ratings? QA from the QA section is not affected. "
                 "This cannot be undone.")
        if st.button("Delete ratings", key=f"sc_del_{fkey}"):
            err = sc.delete_score(rid, month)
            if err:
                st.error(f"Could not delete: {err}")
            else:
                st.toast("Ratings deleted")
                st.rerun()
