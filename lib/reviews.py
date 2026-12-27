"""Year-end performance reviews inside the ZEVO Performance Hub.

Follows Kristine's Performance Review Template: review details, goals review,
quarterly performance, core competencies, strengths and development areas,
a scorecard tally (Exceeds = 3, Meets = 2, Needs Improvement = 1), the
overall rating, next period's plan, then employee comments and sign-off.

Flow:
  draft            Weng or Kristine is writing it; the employee can't see it
  shared           the employee can read it, add comments and sign off
  employee_signed  the employee signed; the reviewer signs to finish
  completed        both signed; read-only (a manager can reopen it)
Nobody writes their own review: Weng's is Kristine's to write, and the reverse.

Table: scorecard_reviews (sql/migrations/2026_12_27_year_end_reviews.sql),
one row per roster member per year.
"""

from __future__ import annotations

import html
import io
from datetime import datetime, timezone

import streamlit as st

from lib import db
from lib import scorecard as sc

RATINGS = ["Exceeds", "Meets", "Needs Improvement"]
RATING_POINTS = {"Exceeds": 3, "Meets": 2, "Needs Improvement": 1}
RATING_MEANING = {
    "Exceeds": "Consistently goes beyond what the role requires. Results are well above expectations and the "
               "person often raises the bar for others.",
    "Meets": "Reliably delivers what the role requires, with good quality and on time. This is solid, expected "
             "performance.",
    "Needs Improvement": "Falls short of what the role requires in one or more areas. Specific support and a clear "
                         "plan are needed to close the gap.",
}
# The four goals in the template, each tied to the scorecard metric it reports on.
DEFAULT_GOALS = [("CSAT", "csat"), ("QA", "qa"), ("Schedule Adherence", "sched"), ("Ticket Handling", "tht")]
COMPETENCIES = [
    ("Quality of work", "Accurate, thorough work that rarely needs rework"),
    ("Productivity and reliability", "Meets deadlines and follows through on commitments"),
    ("Communication", "Shares information clearly and keeps others informed"),
    ("Teamwork and collaboration", "Helps teammates and works well across groups"),
    ("Problem solving and initiative", "Spots issues early and acts without being asked"),
    ("Learning and adaptability", "Builds new skills and handles change well"),
    ("Attendance and punctuality", "Shows up on time, gives notice of absences and keeps unplanned leave low"),
]
ALL_QUARTERS = ["Q1", "Q2", "Q3", "Q4"]
DEFAULT_QUARTERS = ["Q2", "Q3", "Q4"]
PLAN_ROWS = 3
STATUS_LABEL = {"draft": "Draft", "shared": "With employee", "employee_signed": "Employee signed",
                "completed": "Completed"}
VISIBLE_TO_EMPLOYEE = ("shared", "employee_signed", "completed")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _norm(s) -> str:
    return (s or "").strip().lower()


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------
@st.cache_data(ttl=30, show_spinner=False)
def list_reviews() -> list[dict]:
    c = db.get_client()
    if not c:
        return []
    try:
        return c.table("scorecard_reviews").select("*").execute().data or []
    except Exception:
        return []


def get_review(roster_id: str, year: int) -> dict | None:
    return next((r for r in list_reviews() if r["roster_id"] == roster_id and int(r["year"]) == int(year)), None)


def save_review(row: dict) -> str | None:
    c = db.get_client()
    if not c:
        return "Database is not connected. Check the Supabase URL and key in Secrets."
    try:
        c.table("scorecard_reviews").upsert({**row, "updated_at": _now()}, on_conflict="roster_id,year").execute()
        list_reviews.clear()
        return None
    except Exception as e:  # noqa: BLE001
        return str(e)


def delete_review(roster_id: str, year: int) -> str | None:
    c = db.get_client()
    if not c:
        return "Database is not connected."
    try:
        c.table("scorecard_reviews").delete().eq("roster_id", roster_id).eq("year", int(year)).execute()
        list_reviews.clear()
        return None
    except Exception as e:  # noqa: BLE001
        return str(e)


# ---------------------------------------------------------------------------
# Who may do what
# ---------------------------------------------------------------------------
def can_write() -> bool:
    """Weng and Kristine write reviews."""
    return sc.is_manager()


def team_leads_can_view() -> bool:
    return bool(sc.get_settings().get("reviews_team_leads"))


def self_member() -> dict | None:
    """The signed-in person's own roster entry: an agent's linked entry, or a
    reviewer's (e.g. Weng, who is on the roster under Kristine)."""
    who = sc.signed_in()
    if who["agent"]:
        m = sc.own_member()
        if m:
            return m
    name = who["reviewer"] or (who["team_lead"] or {}).get("name")
    if not name:
        return None
    first = _norm(name).split(" ")[0]
    roster = sc.list_roster()
    hit = next((m for m in roster if _norm(m.get("name")) == _norm(name)), None)
    if hit:
        return hit
    # Roster names like "Weng" for Weng Yee: a one-word roster name matching the first name.
    return next((m for m in roster if " " not in _norm(m.get("name")) and _norm(m.get("name")) == first), None)


def is_own(member: dict) -> bool:
    me = self_member()
    return bool(me and me["id"] == member["id"])


# ---------------------------------------------------------------------------
# Numbers the hub already has, shown as evidence next to the ratings
# ---------------------------------------------------------------------------
def year_evidence(member: dict, year: int) -> dict:
    """Year averages per scorecard metric and each quarter's average overall score."""
    scores = sc.score_map()
    months = [f"{year}-{m:02d}" for m in range(1, 13)]
    effs = {m: sc.effective(member, m, scores) for m in months}
    metric = {}
    for mt in sc.METRICS:
        vals = [e[mt["k"]] for e in effs.values() if e.get(mt["k"]) is not None]
        metric[mt["k"]] = (sum(vals) / len(vals), len(vals)) if vals else (None, 0)
    audits = sum(e.get("qa_count") or 0 for e in effs.values())
    quarters = {}
    for i, q in enumerate(ALL_QUARTERS):
        qs = [sc.overall(effs[f"{year}-{i * 3 + j + 1:02d}"]) for j in range(3)]
        qs = [v for v in qs if v is not None]
        quarters[q] = (sum(qs) / len(qs), len(qs)) if qs else (None, 0)
    return {"metric": metric, "audits": audits, "quarters": quarters}


def evidence_line(ev: dict, key: str | None) -> str:
    if not key:
        return ""
    avg, n = ev["metric"].get(key, (None, 0))
    if avg is None:
        return "No scorecard data for this year yet."
    extra = f", {ev['audits']} audits" if key == "qa" and ev["audits"] else ""
    return f"Hub: {sc.fmt(avg)} average over {n} month{'s' if n != 1 else ''}{extra}"


def quarter_line(ev: dict, q: str) -> str:
    avg, n = ev["quarters"].get(q, (None, 0))
    if avg is None:
        return "No fully scored months in this quarter."
    return f"Hub: overall scorecard {sc.fmt(avg)} ({n} of 3 months fully scored)"


# ---------------------------------------------------------------------------
# Review content
# ---------------------------------------------------------------------------
def blank_content() -> dict:
    return {
        "goals": [{"goal": g, "metric": k, "evidence": "", "rating": None} for g, k in DEFAULT_GOALS],
        "quarters": DEFAULT_QUARTERS[:],
        "quarter_rows": {q: {"achievements": "", "challenges": "", "rating": None, "comments": ""}
                         for q in ALL_QUARTERS},
        "competencies": [{"name": n, "good": g, "rating": None, "comments": ""} for n, g in COMPETENCIES],
        "strengths": "", "development": "", "overall_rating": None, "summary": "",
        "plan": [{"action": "", "measure": "", "support": "", "target": ""} for _ in range(PLAN_ROWS)],
    }


def content_of(review: dict | None) -> dict:
    base = blank_content()
    if review and review.get("content"):
        saved = review["content"]
        base.update({k: v for k, v in saved.items() if k in base})
        base["quarter_rows"] = {**blank_content()["quarter_rows"], **(saved.get("quarter_rows") or {})}
    return base


def tally(content: dict) -> list[dict]:
    """The template's Scorecard table: counts per rating and the 1-3 average."""
    areas = [
        ("Goals review", [g.get("rating") for g in content["goals"]]),
        ("Core competencies", [c.get("rating") for c in content["competencies"]]),
        (f"Quarterly performance ({quarter_span(content['quarters'])})",
         [content["quarter_rows"].get(q, {}).get("rating") for q in content["quarters"]]),
    ]
    rows, all_pts = [], []
    for name, ratings in areas:
        pts = [RATING_POINTS[r] for r in ratings if r in RATING_POINTS]
        all_pts += pts
        rows.append({"Area": name, "Items rated": len(ratings),
                     **{r: sum(1 for x in ratings if x == r) for r in RATINGS},
                     "Average score (1-3)": round(sum(pts) / len(pts), 2) if pts else None})
    total = {"Area": "Total", "Items rated": sum(r["Items rated"] for r in rows),
             **{r: sum(row[r] for row in rows) for r in RATINGS},
             "Average score (1-3)": round(sum(all_pts) / len(all_pts), 2) if all_pts else None}
    return rows + [total]


def guide_rating(avg) -> str | None:
    if avg is None:
        return None
    return "Exceeds" if avg >= 2.5 else "Meets" if avg >= 1.75 else "Needs Improvement"


def quarter_span(quarters: list[str]) -> str:
    qs = [q for q in ALL_QUARTERS if q in quarters]
    if not qs:
        return "none"
    if len(qs) == 1:
        return qs[0]
    contiguous = len(qs) == ALL_QUARTERS.index(qs[-1]) - ALL_QUARTERS.index(qs[0]) + 1
    return f"{qs[0]}\u2013{qs[-1]}" if contiguous else ", ".join(qs)


def missing_ratings(content: dict) -> list[str]:
    out = [f"Goal {i + 1}" for i, g in enumerate(content["goals"]) if not g.get("rating")]
    out += [q for q in content["quarters"] if not content["quarter_rows"].get(q, {}).get("rating")]
    out += [c["name"] for c in content["competencies"] if not c.get("rating")]
    if not content.get("overall_rating"):
        out.append("Overall rating")
    return out


def fmt_when(ts) -> str:
    if not ts:
        return ""
    try:
        return datetime.fromisoformat(str(ts).replace("Z", "+00:00")).strftime("%b %d, %Y")
    except ValueError:
        return str(ts)[:10]


# ---------------------------------------------------------------------------
# Read-only view
# ---------------------------------------------------------------------------
_CSS = """
<style>
.yr-tbl{width:100%;border-collapse:collapse;font-size:.9rem;background:#fff;margin:.25rem 0 1rem}
.yr-tbl th{background:#E8F0F9;text-align:left;padding:8px 12px;font-size:.72rem;text-transform:uppercase;letter-spacing:.05em;color:#1C3A5E}
.yr-tbl td{padding:9px 12px;border-top:1px solid #E8EEF5;vertical-align:top}
.yr-tbl td.k{font-weight:600;color:#1C3A5E;width:28%}
.yr-r{display:inline-block;padding:2px 10px;border-radius:999px;font-size:.75rem;font-weight:700;white-space:nowrap}
.yr-r.ex{background:#DCF1E5;color:#1F6B44}.yr-r.me{background:#E8F0F9;color:#2D5F8F}
.yr-r.ni{background:#FBE6E8;color:#A3283A}.yr-r.no{background:#EEF1F5;color:#4A5B70}
.yr-ev{font-size:.78rem;color:#4A5B70}
.yr-box{background:#fff;border:1px solid #D7E1EC;border-radius:10px;padding:12px 16px;margin:.25rem 0 1rem;white-space:pre-wrap}
</style>
"""


def inject_css() -> None:
    st.markdown(_CSS, unsafe_allow_html=True)


def badge(r) -> str:
    cls = {"Exceeds": "ex", "Meets": "me", "Needs Improvement": "ni"}.get(r, "no")
    return f'<span class="yr-r {cls}">{html.escape(r or "Not rated")}</span>'


def _t(s) -> str:
    return html.escape(s or "").replace("\n", "<br>") or "<span class='yr-ev'>\u2013</span>"


def _table(headers: list[str], rows: list[list[str]]) -> None:
    head = "".join(f"<th>{html.escape(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    st.markdown(f"<table class='yr-tbl'><tr>{head}</tr>{body}</table>", unsafe_allow_html=True)


def render_review(member: dict, review: dict, ev: dict | None = None, show_employee: bool = True) -> None:
    """The whole review, read-only, laid out like the template."""
    c = content_of(review)
    d = review.get("details") or {}
    emp = review.get("employee_input") or {}
    goal_comments = emp.get("goal_comments") or []
    sf = self_of(review) if self_status(review) == "submitted" else None
    st.subheader("Review details")
    _table(["Field", "Details"], [
        ["<b>Employee name</b>", _t(member["name"])], ["<b>Job title</b>", _t(d.get("job_title"))],
        ["<b>Department / team</b>", _t(d.get("department"))], ["<b>Reviewer (manager)</b>", _t(d.get("reviewer"))],
        ["<b>Review period</b>", _t(d.get("review_period"))], ["<b>Review date</b>", _t(d.get("review_date"))]])
    st.subheader("Goals review")
    _table(["Goal", "Key results / evidence", "Self-rating", "Rating", "Employee comments"], [
        [f"<b>{i + 1}. {_t(g['goal'])}</b>" + (f"<br><span class='yr-ev'>{html.escape(evidence_line(ev, g.get('metric')))}</span>"
                                              if ev and g.get("metric") else ""),
         _t(g.get("evidence")), _self_badge(sf, "goals", i), badge(g.get("rating")),
         _t(goal_comments[i] if i < len(goal_comments) else "")] for i, g in enumerate(c["goals"])])
    st.subheader(f"Quarterly performance ({quarter_span(c['quarters'])})")
    _table(["Quarter", "Key achievements", "Challenges / gaps", "Self-rating", "Rating", "Reviewer comments"], [
        [f"<b>{q}</b>" + (f"<br><span class='yr-ev'>{html.escape(quarter_line(ev, q))}</span>" if ev else ""),
         _t(c["quarter_rows"][q]["achievements"]), _t(c["quarter_rows"][q]["challenges"]),
         _self_badge(sf, "quarter", q), badge(c["quarter_rows"][q]["rating"]), _t(c["quarter_rows"][q]["comments"])]
        for q in ALL_QUARTERS if q in c["quarters"]])
    st.subheader("Core competencies")
    _table(["Competency", "What good looks like", "Self-rating", "Rating", "Examples / comments"], [
        [f"<b>{_t(x['name'])}</b>", _t(x["good"]), _self_badge(sf, "comp", i), badge(x.get("rating")),
         _t(x.get("comments"))] for i, x in enumerate(c["competencies"])])
    st.subheader("Strengths and development areas")
    st.markdown("**Key strengths**")
    st.markdown(f"<div class='yr-box'>{_t(c['strengths'])}</div>", unsafe_allow_html=True)
    st.markdown("**Areas for development**")
    st.markdown(f"<div class='yr-box'>{_t(c['development'])}</div>", unsafe_allow_html=True)
    render_tally(c)
    st.subheader("Overall rating")
    st.markdown(f"**Overall rating:** {badge(c.get('overall_rating'))}", unsafe_allow_html=True)
    st.markdown(f"<div class='yr-box'>{_t(c['summary'])}</div>", unsafe_allow_html=True)
    st.subheader("Goals and development plan for next period")
    _table(["Goal or development action", "How success is measured", "Support needed", "Target date"], [
        [f"{i + 1}. {_t(p['action'])}", _t(p["measure"]), _t(p["support"]), _t(p["target"])]
        for i, p in enumerate(c["plan"])])
    if c.get("overall_rating") == "Needs Improvement":
        st.caption("Needs Improvement overall: add a follow-up check-in within 30 to 60 days to review progress.")
    if show_employee:
        st.subheader("Employee comments and sign-off")
        st.markdown(f"<div class='yr-box'>{_t(emp.get('comments'))}</div>", unsafe_allow_html=True)
        render_signoff(review)


def render_tally(content: dict) -> None:
    import pandas as pd
    st.subheader("Scorecard")
    rows = tally(content)
    st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
    g = guide_rating(rows[-1]["Average score (1-3)"])
    st.caption("Exceeds = 3, Meets = 2, Needs Improvement = 1. As a guide, 2.5 or higher points to Exceeds, "
               "1.75 to 2.49 to Meets, below 1.75 to Needs Improvement."
               + (f" This review's average points to **{g}**." if g else ""))


def render_signoff(review: dict) -> None:
    d = review.get("details") or {}
    _table(["", "Name", "Signed", "Date"], [
        ["<b>Employee</b>", _t(review.get("employee_signed_name")),
         "Signed in the hub" if review.get("employee_signed_at") else "", fmt_when(review.get("employee_signed_at"))],
        ["<b>Reviewer</b>", _t(review.get("reviewer_signed_name")),
         "Signed in the hub" if review.get("reviewer_signed_at") else "", fmt_when(review.get("reviewer_signed_at"))],
        ["<b>Second-level manager / HR (optional)</b>", _t(d.get("hr_name")), "", _t(d.get("hr_date"))]])
    st.caption("Signing confirms the review was discussed, not necessarily that the employee agrees with it.")


# ---------------------------------------------------------------------------
# Word download, laid out like the template
# ---------------------------------------------------------------------------
def to_docx(member: dict, review: dict, year: int) -> bytes:
    from docx import Document
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor

    c = content_of(review)
    d = review.get("details") or {}
    emp = review.get("employee_input") or {}
    gc = emp.get("goal_comments") or []
    doc = Document()
    st_ = doc.styles["Normal"]
    st_.font.name = "Arial"
    st_.font.size = Pt(10)

    def shade(cell, hexcolor):
        tcPr = cell._tc.get_or_add_tcPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:color"), "auto")
        shd.set(qn("w:fill"), hexcolor)
        tcPr.append(shd)

    def table(headers, rows):
        t = doc.add_table(rows=1, cols=len(headers))
        t.style = "Table Grid"
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        for i, h in enumerate(headers):
            cell = t.rows[0].cells[i]
            cell.text = ""
            run = cell.paragraphs[0].add_run(h)
            run.bold = True
            shade(cell, "E8F0F9")
        for r in rows:
            cells = t.add_row().cells
            for i, v in enumerate(r):
                bold = isinstance(v, tuple)
                text = v[0] if bold else v
                cells[i].text = ""
                run = cells[i].paragraphs[0].add_run(str(text or ""))
                run.bold = bold
        doc.add_paragraph()
        return t

    def h(text):
        p = doc.add_heading(text, level=2)
        for r in p.runs:
            r.font.color.rgb = RGBColor(0x1C, 0x3A, 0x5E)

    title = doc.add_heading(f"Performance Review: {member['name']} ({year})", level=1)
    for r in title.runs:
        r.font.color.rgb = RGBColor(0x1C, 0x3A, 0x5E)
    h("Review details")
    table(["Field", "Details"], [[("Employee name",), member["name"]], [("Job title",), d.get("job_title")],
                                 [("Department / team",), d.get("department")],
                                 [("Reviewer (manager)",), d.get("reviewer")],
                                 [("Review period",), d.get("review_period")], [("Review date",), d.get("review_date")]])
    h("Rating scale")
    table(["Rating", "What it means"], [[(r,), RATING_MEANING[r]] for r in RATINGS])
    h("Goals review")
    sf = self_of(review) if self_status(review) == "submitted" else None
    sr = lambda kind, k: _self_rating(sf, kind, k) or ""  # noqa: E731
    table(["Goal", "Key results / evidence", "Self-rating", "Rating", "Employee comments"],
          [[(f"{i + 1}. {g['goal']}",), g.get("evidence"), sr("goals", i), g.get("rating"), gc[i] if i < len(gc) else ""]
           for i, g in enumerate(c["goals"])])
    h(f"Quarterly performance ({quarter_span(c['quarters'])})")
    table(["Quarter", "Key achievements", "Challenges / gaps", "Self-rating", "Rating", "Reviewer comments"],
          [[(q,), c["quarter_rows"][q]["achievements"], c["quarter_rows"][q]["challenges"], sr("quarter", q),
            c["quarter_rows"][q]["rating"], c["quarter_rows"][q]["comments"]] for q in ALL_QUARTERS if q in c["quarters"]])
    h("Core competencies")
    table(["Competency", "What good looks like", "Self-rating", "Rating", "Examples / comments"],
          [[(x["name"],), x["good"], sr("comp", i), x.get("rating"), x.get("comments")]
           for i, x in enumerate(c["competencies"])])
    h("Strengths and development areas")
    p = doc.add_paragraph()
    p.add_run("Key strengths: ").bold = True
    p.add_run(c["strengths"] or "")
    p = doc.add_paragraph()
    p.add_run("Areas for development: ").bold = True
    p.add_run(c["development"] or "")
    h("Scorecard")
    rows = tally(c)
    table(["Area", "Items rated"] + RATINGS + ["Average score (1-3)"],
          [[(r["Area"],) if r["Area"] == "Total" else r["Area"], r["Items rated"], *[r[x] for x in RATINGS],
            "" if r["Average score (1-3)"] is None else f"{r['Average score (1-3)']:.2f}"] for r in rows])
    h("Overall rating")
    p = doc.add_paragraph()
    p.add_run("Overall rating: ").bold = True
    p.add_run(c.get("overall_rating") or "")
    p = doc.add_paragraph()
    p.add_run("Summary: ").bold = True
    p.add_run(c["summary"] or "")
    h("Goals and development plan for next period")
    table(["Goal or development action", "How success is measured", "Support needed", "Target date"],
          [[f"{i + 1}. {x['action']}", x["measure"], x["support"], x["target"]] for i, x in enumerate(c["plan"])])
    if sf:
        h("Employee self-review")
        for label, key in (("Key strengths", "strengths"), ("Areas for development", "development")):
            p = doc.add_paragraph()
            p.add_run(f"{label}: ").bold = True
            p.add_run(sf.get(key) or "")
        table(["Proposed goal or development action", "How success is measured", "Support needed", "Target date"],
              [[f"{i + 1}. {x['action']}", x["measure"], x["support"], x["target"]] for i, x in enumerate(sf["plan"])])
    h("Employee comments and sign-off")
    p = doc.add_paragraph()
    p.add_run("Employee comments: ").bold = True
    p.add_run(emp.get("comments") or "")
    doc.add_paragraph("Signing confirms the review was discussed, not necessarily that the employee agrees with it.")
    table(["", "Name", "Signature", "Date"], [
        [("Employee",), review.get("employee_signed_name"),
         "Signed in ZEVO Performance Hub" if review.get("employee_signed_at") else "",
         fmt_when(review.get("employee_signed_at"))],
        [("Reviewer",), review.get("reviewer_signed_name"),
         "Signed in ZEVO Performance Hub" if review.get("reviewer_signed_at") else "",
         fmt_when(review.get("reviewer_signed_at"))],
        [("Second-level manager / HR (optional)",), d.get("hr_name"), "", d.get("hr_date")]])
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def download_button(member: dict, review: dict, year: int, key: str) -> None:
    try:
        data = to_docx(member, review, year)
    except Exception as e:  # noqa: BLE001
        st.caption(f"Word download unavailable: {e}")
        return
    safe = "".join(ch for ch in member["name"] if ch.isalnum() or ch in " -_").strip().replace(" ", "_")
    st.download_button("Download as Word", data, file_name=f"Performance_Review_{safe}_{year}.docx",
                       mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                       icon=":material/download:", key=key)


# ---------------------------------------------------------------------------
# The employee's part: comments and sign-off
# ---------------------------------------------------------------------------
def signer_name(member: dict) -> str:
    who = sc.signed_in()
    return (who["agent"] or {}).get("name") or who["reviewer"] or (who["team_lead"] or {}).get("name") or member["name"]


def render_employee_panel(member: dict, review: dict, year: int) -> None:
    """What the employee sees: the review, then their comments and sign-off."""
    ev = year_evidence(member, year)
    render_review(member, review, ev, show_employee=False)
    if self_status(review) != "not_started":
        with st.expander("My self-review"):
            render_self(member, review, year)
    st.subheader("Employee comments and sign-off")
    emp = dict(review.get("employee_input") or {})
    c = content_of(review)
    fkey = f"{member['id']}_{year}"
    if review.get("status") == "shared":
        st.caption("Add your view of the review, including anything you agree or disagree with, then sign off. "
                   "Signing confirms the review was discussed, not necessarily that you agree with it.")
        with st.form(f"yr_emp_{fkey}"):
            gc = list(emp.get("goal_comments") or [])
            new_gc = []
            for i, g in enumerate(c["goals"]):
                new_gc.append(st.text_area(f"Your comments on goal {i + 1}: {g['goal']}",
                                           value=gc[i] if i < len(gc) else "", key=f"yr_emp_g{i}_{fkey}", height=80))
            comments = st.text_area("Your comments on the review", value=emp.get("comments") or "",
                                    key=f"yr_emp_c_{fkey}", height=140)
            agree = st.checkbox("I have discussed this review with my reviewer", key=f"yr_emp_ok_{fkey}")
            b1, b2 = st.columns(2)
            save = b1.form_submit_button("Save comments", use_container_width=True)
            sign = b2.form_submit_button("Sign off", type="primary", use_container_width=True)
        if save or sign:
            merged = dict(review.get("employee_input") or {})  # keeps the self-review
            merged.update(goal_comments=[x.strip() for x in new_gc], comments=comments.strip())
            row = {"roster_id": member["id"], "year": int(year), "employee_input": merged}
            if sign:
                if not agree:
                    st.error("Tick the box to confirm you've discussed the review, then sign off.")
                    return
                row.update(status="employee_signed", employee_signed_name=signer_name(member),
                           employee_signed_at=_now())
            err = save_review(row)
            if err:
                st.error(f"Could not save: {err}")
            else:
                st.toast("Signed off. Your reviewer will sign next." if sign else "Comments saved")
                st.rerun()
    else:
        st.markdown(f"<div class='yr-box'>{_t(emp.get('comments'))}</div>", unsafe_allow_html=True)
        render_signoff(review)
    download_button(member, review, year, key=f"yr_dl_emp_{fkey}")



# ---------------------------------------------------------------------------
# Self-review: the employee fills in the template (everything but the overall
# rating) and submits it; the reviewer then writes theirs beside it. Stored in
# employee_input["self"], submitted time in employee_input["self_submitted_at"].
# ---------------------------------------------------------------------------
def blank_self(review: dict | None = None) -> dict:
    c = content_of(review) if review and review.get("content") else blank_content()
    return {
        "goals": [{"goal": g["goal"], "metric": g.get("metric"), "evidence": "", "rating": None} for g in c["goals"]],
        "quarters": c["quarters"][:],
        "quarter_rows": {q: {"achievements": "", "challenges": "", "rating": None} for q in ALL_QUARTERS},
        "competencies": [{"name": n, "good": g, "rating": None, "comments": ""} for n, g in COMPETENCIES],
        "strengths": "", "development": "",
        "plan": [{"action": "", "measure": "", "support": "", "target": ""} for _ in range(PLAN_ROWS)],
    }


def self_of(review: dict | None) -> dict:
    base = blank_self(review)
    saved = ((review or {}).get("employee_input") or {}).get("self") or {}
    for k in ("strengths", "development", "quarters"):
        if saved.get(k) is not None:
            base[k] = saved[k]
    for k in ("goals", "competencies", "plan"):
        for i, row in enumerate(saved.get(k) or []):
            if i < len(base[k]):
                base[k][i].update({kk: vv for kk, vv in row.items() if kk not in ("goal", "name", "good", "metric")})
    for q, row in (saved.get("quarter_rows") or {}).items():
        if q in base["quarter_rows"]:
            base["quarter_rows"][q].update(row)
    return base


def self_status(review: dict | None) -> str:
    emp = (review or {}).get("employee_input") or {}
    if emp.get("self_submitted_at"):
        return "submitted"
    return "draft" if emp.get("self") else "not_started"


SELF_LABEL = {"not_started": "Not started", "draft": "In progress", "submitted": "Submitted"}


def _self_rating(sf, kind, k):
    if not sf:
        return None
    if kind == "goals":
        return sf["goals"][k]["rating"] if k < len(sf["goals"]) else None
    if kind == "quarter":
        return (sf["quarter_rows"].get(k) or {}).get("rating")
    return sf["competencies"][k]["rating"] if k < len(sf["competencies"]) else None


def _self_badge(sf, kind, k) -> str:
    return badge(_self_rating(sf, kind, k)) if sf else "<span class='yr-ev'>\u2013</span>"


def missing_self(sf: dict) -> list[str]:
    out = [f"Goal {i + 1}" for i, g in enumerate(sf["goals"]) if not g.get("rating")]
    out += [q for q in sf["quarters"] if not sf["quarter_rows"].get(q, {}).get("rating")]
    out += [c["name"] for c in sf["competencies"] if not c.get("rating")]
    return out


def render_self(member: dict, review: dict, year: int) -> None:
    """The employee's self-review, read-only."""
    sf = self_of(review)
    emp = review.get("employee_input") or {}
    if emp.get("self_submitted_at"):
        st.caption(f"Submitted {fmt_when(emp['self_submitted_at'])}")
    _table(["Goal", "Key results / evidence", "Self-rating"],
           [[f"<b>{i + 1}. {_t(g['goal'])}</b>", _t(g["evidence"]), badge(g["rating"])] for i, g in enumerate(sf["goals"])])
    _table(["Quarter", "Key achievements", "Challenges / gaps", "Self-rating"],
           [[f"<b>{q}</b>", _t(sf["quarter_rows"][q]["achievements"]), _t(sf["quarter_rows"][q]["challenges"]),
             badge(sf["quarter_rows"][q]["rating"])] for q in ALL_QUARTERS if q in sf["quarters"]])
    _table(["Competency", "Self-rating", "Examples / comments"],
           [[f"<b>{_t(x['name'])}</b>", badge(x["rating"]), _t(x["comments"])] for x in sf["competencies"]])
    st.markdown("**Key strengths**")
    st.markdown(f"<div class='yr-box'>{_t(sf['strengths'])}</div>", unsafe_allow_html=True)
    st.markdown("**Areas for development**")
    st.markdown(f"<div class='yr-box'>{_t(sf['development'])}</div>", unsafe_allow_html=True)
    _table(["Proposed goal or development action", "How success is measured", "Support needed", "Target date"],
           [[f"{i + 1}. {_t(p['action'])}", _t(p["measure"]), _t(p["support"]), _t(p["target"])]
            for i, p in enumerate(sf["plan"])])


def render_self_form(member: dict, review: dict | None, year: int) -> None:
    """The employee fills in their self-review: everything in the template except the overall rating."""
    sf = self_of(review)
    ev = year_evidence(member, year)
    fkey = f"{member['id']}_{year}"
    RATE = [None] + RATINGS

    def rbox(label, value, key):
        return st.selectbox(label, RATE, index=RATE.index(value) if value in RATE else 0, key=key,
                            format_func=lambda x: "Choose a rating" if x is None else x)

    st.caption("Fill in each section about your own year, then submit it to your reviewer. Back every rating with "
               "one or two concrete examples. You can save a draft and come back; once submitted it's locked unless "
               "your reviewer sends it back.")
    with st.expander("Rating scale"):
        for r in RATINGS:
            st.markdown(f"**{r}**: {RATING_MEANING[r]}")
    with st.form(f"yr_self_{fkey}"):
        st.subheader("Goals review")
        goals = []
        for i, g in enumerate(sf["goals"]):
            c1, c2, c3 = st.columns([1.2, 3, 1.3])
            c1.markdown(f"**{i + 1}. {html.escape(g['goal'])}**")
            if g.get("metric"):
                c1.caption(evidence_line(ev, g["metric"]))
            evid = c2.text_area("Key results / evidence", value=g["evidence"], key=f"yr_sg_e{i}_{fkey}", height=90)
            with c3:
                r = rbox("Self-rating", g["rating"], f"yr_sg_r{i}_{fkey}")
            goals.append({"evidence": evid.strip(), "rating": r})
        st.subheader("Quarterly performance")
        qrows = {}
        for q in [q for q in ALL_QUARTERS if q in sf["quarters"]]:
            cur = sf["quarter_rows"][q]
            st.markdown(f"**{q}** &nbsp; <span class='yr-ev'>{quarter_line(ev, q)}</span>", unsafe_allow_html=True)
            q1, q2, q3 = st.columns([2, 2, 1.2])
            qrows[q] = {"achievements": q1.text_area("Key achievements", value=cur["achievements"],
                                                     key=f"yr_sq_a{q}_{fkey}", height=90).strip(),
                        "challenges": q2.text_area("Challenges / gaps", value=cur["challenges"],
                                                   key=f"yr_sq_c{q}_{fkey}", height=90).strip()}
            with q3:
                qrows[q]["rating"] = rbox("Self-rating", cur["rating"], f"yr_sq_r{q}_{fkey}")
        st.subheader("Core competencies")
        comps = []
        for i, x in enumerate(sf["competencies"]):
            k1, k2, k3 = st.columns([2, 1.2, 3])
            k1.markdown(f"**{x['name']}**  \n<span class='yr-ev'>{x['good']}</span>", unsafe_allow_html=True)
            with k2:
                r = rbox("Self-rating", x["rating"], f"yr_sc_r{i}_{fkey}")
            cm = k3.text_area("Examples / comments", value=x["comments"], key=f"yr_sc_m{i}_{fkey}", height=80)
            comps.append({"rating": r, "comments": cm.strip()})
        st.subheader("Strengths and development areas")
        strengths = st.text_area("Key strengths: two or three things you do especially well, each with an example",
                                 value=sf["strengths"], key=f"yr_s_str_{fkey}", height=110)
        development = st.text_area("Areas for development: one to three areas you want to focus on next period",
                                   value=sf["development"], key=f"yr_s_dev_{fkey}", height=110)
        st.subheader("Goals and development plan for next period")
        st.caption("Your proposed goals. You'll agree the final plan with your reviewer.")
        plan = []
        for i, p in enumerate(sf["plan"]):
            p1, p2, p3, p4 = st.columns([2.2, 2, 2, 1.2])
            plan.append({"action": p1.text_input(f"{i + 1}. Goal or development action", value=p["action"],
                                                 key=f"yr_sp_a{i}_{fkey}").strip(),
                         "measure": p2.text_input("How success is measured", value=p["measure"],
                                                  key=f"yr_sp_m{i}_{fkey}").strip(),
                         "support": p3.text_input("Support needed", value=p["support"], key=f"yr_sp_s{i}_{fkey}").strip(),
                         "target": p4.text_input("Target date", value=p["target"], key=f"yr_sp_t{i}_{fkey}").strip()})
        b1, b2 = st.columns(2)
        save = b1.form_submit_button("Save draft", use_container_width=True)
        submit = b2.form_submit_button("Submit to my reviewer", type="primary", use_container_width=True)
    if not (save or submit):
        return
    new = {"goals": goals, "quarters": sf["quarters"], "quarter_rows": qrows, "competencies": comps,
           "strengths": strengths.strip(), "development": development.strip(), "plan": plan}
    emp = dict((review or {}).get("employee_input") or {})
    emp["self"] = new
    missing = missing_self(self_of({"content": (review or {}).get("content"), "employee_input": emp})) if submit else []
    if submit and not missing:
        emp["self_submitted_at"] = _now()
    err = save_review({"roster_id": member["id"], "year": int(year), "employee_input": emp})
    if err:
        st.error(f"Could not save: {err}")
    elif missing:
        st.warning("Saved as a draft. Before submitting, add a self-rating for: " + ", ".join(missing) + ".")
    else:
        st.toast("Submitted to your reviewer" if submit else "Draft saved")
        st.rerun()
