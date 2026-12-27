"""Year-end review · Year-end reviews: Weng and Kristine write each person's
year-end performance review (Kristine's template), share it with them, and
sign once the employee has signed. Team leads get a read-only view of their
team when Settings allows it. app.py only lists this page for those people,
and the check is repeated here."""

from datetime import date

import pandas as pd
import streamlit as st

from lib import reviews as rv
from lib import scorecard as sc
from lib import ui

st.set_page_config(page_title="Year-end reviews · ZEVO Performance Hub", page_icon=":material/insights:",
                   layout="wide")
ui.inject_style()
sc.inject_css()
rv.inject_css()

who = sc.signed_in()
writer = rv.can_write()
lead_view = bool(who["team_lead"]) and rv.team_leads_can_view() and not writer
if not (writer or lead_view):
    st.error("Year-end reviews are written by Weng and Kristine.")
    st.stop()

top_l, top_r = st.columns([3, 1])
with top_l:
    sc.page_title("Year-end reviews", "Performance Review Template · one review per person per year")
with top_r:
    this_year = date.today().year
    years = list(range(2025, this_year + 2))
    year = st.selectbox("Review year", years, index=years.index(this_year), key="yr_year")

roster = sorted([m for m in sc.visible_roster() if m.get("active", True)], key=lambda m: m["name"].lower())
if not roster:
    st.info("No one on the roster yet.")
    st.stop()

# ---------- status of every review this year ----------
rows = []
for m in roster:
    r = rv.get_review(m["id"], year)
    own = rv.is_own(m)
    hidden = (own or lead_view) and (not r or r.get("status") not in rv.VISIBLE_TO_EMPLOYEE)
    started = bool(r and (r.get("content") or r.get("status") != "draft"))
    rows.append({"Name": m["name"], "Team lead": m.get("team_lead") or "",
                 "Self-review": rv.SELF_LABEL[rv.self_status(r)],
                 "Status": "Not started" if not started else rv.STATUS_LABEL.get(r.get("status"), r.get("status")),
                 "Overall rating": "" if hidden or not r else (rv.content_of(r).get("overall_rating") or ""),
                 "Last saved by": "" if hidden or not r else (r.get("updated_by") or "")})
df = pd.DataFrame(rows)
k1, k2, k3, k4, k5 = st.columns(5)
k5.metric("Self-reviews in", int((df["Self-review"] == "Submitted").sum()))
k1.metric("People", len(df))
k2.metric("Not started", int((df["Status"] == "Not started").sum()))
k3.metric("In progress", int(df["Status"].isin(["Draft", "With employee", "Employee signed"]).sum()))
k4.metric("Completed", int((df["Status"] == "Completed").sum()))
with st.expander(f"All reviews for {year}", expanded=False):
    st.dataframe(df, hide_index=True, use_container_width=True)

names = {m["id"]: m["name"] for m in roster}
rid = st.selectbox("Person", list(names), format_func=lambda i: names[i], key="yr_person")
member = next(m for m in roster if m["id"] == rid)
review = rv.get_review(rid, year)
status = (review or {}).get("status")
fkey = f"{rid}_{year}"
st.divider()

# ---------- your own review: written by the other manager ----------
if rv.is_own(member):
    st.info("This is your own review, so the other manager writes it. Open it from **My year-end review** "
            "once it's shared with you.")
    st.stop()

# ---------- team lead: read-only ----------
if lead_view:
    if not review or status not in rv.VISIBLE_TO_EMPLOYEE:
        st.info(f"{member['name']}'s {year} review hasn't been shared yet.")
    else:
        st.caption(f"Status: {rv.STATUS_LABEL[status]}")
        rv.render_review(member, review, rv.year_evidence(member, year))
    st.stop()

me = who["reviewer"]
ev = rv.year_evidence(member, year)

# ---------- signed reviews are locked ----------
if status in ("employee_signed", "completed"):
    st.markdown(f"**{member['name']} · {year}** &nbsp; Status: **{rv.STATUS_LABEL[status]}**")
    rv.render_review(member, review, ev)
    c1, c2, c3 = st.columns(3)
    with c1:
        rv.download_button(member, review, year, key=f"yr_dl_{fkey}")
    if status == "employee_signed":
        if c2.button("Sign as reviewer", type="primary", key=f"yr_sign_{fkey}", use_container_width=True):
            err = rv.save_review({"roster_id": rid, "year": int(year), "status": "completed",
                                  "reviewer_signed_name": me, "reviewer_signed_at": rv._now(), "updated_by": me})
            st.error(f"Could not save: {err}") if err else (st.toast("Review completed"), st.rerun())
    with c3.popover("Reopen for changes", use_container_width=True):
        st.write("Reopening clears both signatures and moves the review back to draft, hidden from the employee. "
                 "Their comments are kept.")
        if st.button("Reopen", key=f"yr_reopen_{fkey}"):
            err = rv.save_review({"roster_id": rid, "year": int(year), "status": "draft", "updated_by": me,
                                  "employee_signed_name": None, "employee_signed_at": None,
                                  "reviewer_signed_name": None, "reviewer_signed_at": None})
            st.error(f"Could not save: {err}") if err else st.rerun()
    st.stop()

# ---------- write / edit ----------
c = rv.content_of(review)
d = (review or {}).get("details") or {}
emp = (review or {}).get("employee_input") or {}
shown_status = rv.STATUS_LABEL.get(status) if (review and (review.get("content") or status != "draft")) else "Not started"
st.markdown(f"**{member['name']} · {year}** &nbsp; Status: **{shown_status}**")
if status == "shared":
    st.caption(f"{member['name']} can read this review now. Changes you save show up for them straight away.")

self_state = rv.self_status(review)
sf = rv.self_of(review) if self_state != "not_started" else None
if self_state == "submitted":
    with st.expander(f"{member['name']}'s self-review (submitted {rv.fmt_when(emp.get('self_submitted_at'))})",
                     expanded=True):
        rv.render_self(member, review, year)
        if status in (None, "draft"):
            with st.popover("Send it back to them"):
                st.write(f"Unlocks the self-review so {member['name']} can change it and submit again.")
                if st.button("Send back", key=f"yr_selfback_{fkey}"):
                    e2 = dict(emp)
                    e2.pop("self_submitted_at", None)
                    err = rv.save_review({"roster_id": rid, "year": int(year), "employee_input": e2, "updated_by": me})
                    st.error(f"Could not save: {err}") if err else st.rerun()
elif self_state == "draft":
    st.caption(f"{member['name']} has started a self-review but hasn't submitted it yet.")
else:
    st.caption(f"{member['name']} hasn't started a self-review yet.")
if sf and self_state == "submitted" and not any(p.get("action") for p in c["plan"]):
    c["plan"] = [dict(p) for p in sf["plan"]]  # start from the goals they proposed

quarters = st.multiselect("Quarters to rate", rv.ALL_QUARTERS, default=c["quarters"], key=f"yr_q_{fkey}",
                          help="The template rates Q2 to Q4. Add Q1 for someone who was here all year.")
quarters = [q for q in rv.ALL_QUARTERS if q in quarters]
RATE = [None] + rv.RATINGS


def rating_box(label, value, key):
    return st.selectbox(label, RATE, index=RATE.index(value) if value in RATE else 0, key=key,
                        format_func=lambda x: "Choose a rating" if x is None else x)


with st.form(f"yr_form_{fkey}"):
    st.subheader("Review details")
    a, b, cc = st.columns(3)
    job = a.text_input("Job title", value=d.get("job_title") or "", key=f"yr_job_{fkey}")
    dept = b.text_input("Department / team", value=d.get("department") or "", key=f"yr_dept_{fkey}")
    reviewer = cc.text_input("Reviewer (manager)", value=d.get("reviewer") or me, key=f"yr_rev_{fkey}")
    a, b, _ = st.columns(3)
    period = a.text_input("Review period", value=d.get("review_period") or "January-December", key=f"yr_per_{fkey}")
    try:
        rdate_val = date.fromisoformat(d["review_date"]) if d.get("review_date") else None
    except ValueError:
        rdate_val = None
    rdate = b.date_input("Review date", value=rdate_val, key=f"yr_date_{fkey}", format="MM/DD/YYYY")

    with st.expander("Rating scale"):
        for r in rv.RATINGS:
            st.markdown(f"**{r}**: {rv.RATING_MEANING[r]}")
        st.caption("Back every rating with one or two concrete examples from the review period.")

    st.subheader("Goals review")
    st.caption("The goals agreed at the start of the period. The hub's numbers for the year are shown as evidence; "
               "you choose every rating.")
    goals = []
    for i, g in enumerate(c["goals"]):
        g1, g2, g3 = st.columns([1.2, 3, 1.3])
        name = g1.text_input(f"Goal {i + 1}", value=g["goal"], key=f"yr_g{i}_{fkey}")
        if g.get("metric"):
            g1.caption(rv.evidence_line(ev, g["metric"]))
        evid = g2.text_area("Key results / evidence", value=g.get("evidence") or "", key=f"yr_ge{i}_{fkey}",
                            height=90)
        with g3:
            rating = rating_box("Rating", g.get("rating"), f"yr_gr{i}_{fkey}")
        if sf and self_state == "submitted":
            st.caption(f"Self-rating: **{sf['goals'][i]['rating'] or 'none'}**. "
                       f"{sf['goals'][i]['evidence'][:200]}")
        gcm = (emp.get("goal_comments") or [])
        if i < len(gcm) and gcm[i]:
            st.caption(f"Employee comment: {gcm[i]}")
        goals.append({"goal": name.strip(), "metric": g.get("metric"), "evidence": evid.strip(), "rating": rating})

    st.subheader(f"Quarterly performance ({rv.quarter_span(quarters)})")
    st.caption("Rate each quarter on its own so trends across the year are visible.")
    qrows = dict(c["quarter_rows"])
    for q in quarters:
        cur = qrows.get(q) or {}
        st.markdown(f"**{q}** &nbsp; <span class='yr-ev'>{rv.quarter_line(ev, q)}</span>", unsafe_allow_html=True)
        q1, q2, q3, q4 = st.columns([2, 2, 1.2, 2])
        qrows[q] = {
            "achievements": q1.text_area("Key achievements", value=cur.get("achievements") or "",
                                         key=f"yr_qa_{q}_{fkey}", height=90).strip(),
            "challenges": q2.text_area("Challenges / gaps", value=cur.get("challenges") or "",
                                       key=f"yr_qc_{q}_{fkey}", height=90).strip(),
            "rating": None, "comments": "",
        }
        with q3:
            qrows[q]["rating"] = rating_box("Rating", cur.get("rating"), f"yr_qr_{q}_{fkey}")
            if sf and self_state == "submitted":
                st.caption(f"Self: {(sf['quarter_rows'].get(q) or {}).get('rating') or 'none'}")
        qrows[q]["comments"] = q4.text_area("Reviewer comments", value=cur.get("comments") or "",
                                            key=f"yr_qm_{q}_{fkey}", height=90).strip()

    st.subheader("Core competencies")
    st.caption("How the person works, not just what they delivered.")
    comps = []
    for i, x in enumerate(c["competencies"]):
        k1_, k2_, k3_ = st.columns([2, 1.2, 3])
        k1_.markdown(f"**{x['name']}**  \n<span class='yr-ev'>{x['good']}</span>", unsafe_allow_html=True)
        with k2_:
            r = rating_box("Rating", x.get("rating"), f"yr_cr{i}_{fkey}")
            if sf and self_state == "submitted":
                st.caption(f"Self: {sf['competencies'][i]['rating'] or 'none'}")
        cm = k3_.text_area("Examples / comments", value=x.get("comments") or "", key=f"yr_cm{i}_{fkey}", height=80)
        comps.append({"name": x["name"], "good": x["good"], "rating": r, "comments": cm.strip()})

    st.subheader("Strengths and development areas")
    strengths = st.text_area("Key strengths: two or three things this person does especially well, each with an "
                             "example", value=c["strengths"], key=f"yr_str_{fkey}", height=110)
    development = st.text_area("Areas for development: one to three areas to focus on next period, framed as "
                               "specific behaviors", value=c["development"], key=f"yr_dev_{fkey}", height=110)

    st.subheader("Overall rating")
    st.caption("Weigh the goals and competencies together; the overall rating is a judgment, not an average. "
               "The scorecard tally below updates when you save.")
    o1, o2 = st.columns([1, 3])
    with o1:
        overall_rating = rating_box("Overall rating", c.get("overall_rating"), f"yr_or_{fkey}")
    summary = o2.text_area("Summary: two to four sentences on the person's performance this period and the main "
                           "reason for the rating", value=c["summary"], key=f"yr_sum_{fkey}", height=110)

    st.subheader("Goals and development plan for next period")
    st.caption("Agree these together. Keep each goal specific and measurable, with a target date.")
    plan = []
    for i, p in enumerate(c["plan"]):
        p1, p2, p3, p4 = st.columns([2.2, 2, 2, 1.2])
        plan.append({
            "action": p1.text_input(f"{i + 1}. Goal or development action", value=p.get("action") or "",
                                    key=f"yr_pa{i}_{fkey}").strip(),
            "measure": p2.text_input("How success is measured", value=p.get("measure") or "",
                                     key=f"yr_pm{i}_{fkey}").strip(),
            "support": p3.text_input("Support needed", value=p.get("support") or "", key=f"yr_ps{i}_{fkey}").strip(),
            "target": p4.text_input("Target date", value=p.get("target") or "", key=f"yr_pt{i}_{fkey}").strip(),
        })

    with st.expander("Second-level manager / HR sign-off (optional)"):
        h1, h2 = st.columns(2)
        hr_name = h1.text_input("Name", value=d.get("hr_name") or "", key=f"yr_hrn_{fkey}")
        hr_date = h2.text_input("Date", value=d.get("hr_date") or "", key=f"yr_hrd_{fkey}")

    b1, b2 = st.columns(2)
    save = b1.form_submit_button("Save draft" if status in (None, "draft") else "Save changes",
                                 use_container_width=True)
    share = b2.form_submit_button(f"Save and share with {member['name']}", type="primary",
                                  use_container_width=True, disabled=status == "shared")

if save or share:
    content = {"goals": goals, "quarters": quarters, "quarter_rows": qrows, "competencies": comps,
               "strengths": strengths.strip(), "development": development.strip(),
               "overall_rating": overall_rating, "summary": summary.strip(), "plan": plan}
    details = {"job_title": job.strip(), "department": dept.strip(), "reviewer": reviewer.strip(),
               "review_period": period.strip(), "review_date": rdate.isoformat() if rdate else "",
               "hr_name": hr_name.strip(), "hr_date": hr_date.strip()}
    new_status = status or "draft"
    missing = rv.missing_ratings(content) if share else []
    if share and not missing:
        new_status = "shared"
    err = rv.save_review({"roster_id": rid, "year": int(year), "status": new_status, "details": details,
                          "content": content, "updated_by": me})
    if err:
        st.error(f"Could not save: {err}")
    elif missing:
        st.warning("Saved as a draft. Before sharing, add a rating for: " + ", ".join(missing) + ".")
    else:
        st.toast(f"Shared with {member['name']}" if new_status == "shared" and share else "Saved")
        st.rerun()

if review:
    rv.render_tally(c)
    t1, t2, t3 = st.columns(3)
    with t1:
        rv.download_button(member, review, year, key=f"yr_dl_{fkey}")
    if status == "shared":
        with t2.popover("Move back to draft", use_container_width=True):
            st.write(f"Hides the review from {member['name']} until you share it again. Their comments are kept.")
            if st.button("Move to draft", key=f"yr_undraft_{fkey}"):
                err = rv.save_review({"roster_id": rid, "year": int(year), "status": "draft", "updated_by": me})
                st.error(f"Could not save: {err}") if err else st.rerun()
    with t3.popover("Delete review", use_container_width=True):
        st.write(f"Delete {member['name']}'s {year} review, including any employee comments? This cannot be undone.")
        if st.button("Delete review", key=f"yr_del_{fkey}"):
            err = rv.delete_review(rid, year)
            st.error(f"Could not delete: {err}") if err else (st.toast("Review deleted"), st.rerun())
