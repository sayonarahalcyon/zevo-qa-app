"""Scorecard: monthly agent scorecards inside the ZEVO Performance Hub.

Five weighted metrics make up an agent's monthly score (the Zevo Customer
Support Scorecard sheet). QA fills itself from this app's own QA audits:
the average total score of the agent's non-test audits that month, the same
"Avg Score" My Dashboard shows for a monthly period. The other four are
entered by whoever Settings allows (Weng and Kristine always), until each
gets its own section.

Tables (sql/migrations/2026_12_26_scorecard.sql):
  scorecard_roster    -- who gets a scorecard, linked to agents.id when they have a QA account
  scorecard_scores    -- one row per roster member per month (YYYY-MM)
  scorecard_settings  -- key/value switches (who can enter ratings)
"""

from __future__ import annotations

import html
from datetime import date, datetime, timezone

import streamlit as st

from lib import db
from lib import house_rules

METRICS = [
    {"k": "qa", "name": "QA", "short": "QA", "w": 60,
     "desc": "Measures consistency, efficiency, and adherence to processes and policies from first response to resolution."},
    {"k": "csat", "name": "CSAT", "short": "CSAT", "w": 25,
     "desc": "Measures customer interaction."},
    {"k": "tht", "name": "Ticket Handling Time", "short": "THT", "w": 5,
     "desc": "Measures how efficiently tickets are managed from claim to resolution, including timely first responses, "
             "appropriate follow-ups, and closing tickets with clear, complete internal notes."},
    {"k": "sched", "name": "Schedule Adherence", "short": "Schedule", "w": 5,
     "desc": "Evaluates compliance with assigned work schedules, including providing advance notice to the team lead "
             "at least 4 hours before the start of the shift if unable to work."},
    {"k": "slack", "name": "Slack House Rules Adherence", "short": "Slack", "w": 5,
     "desc": "Follows Slack house rules, including maintaining accurate status, keeping notifications enabled during "
             "shift hours, and acknowledging team announcements with an emoji reaction within 72 hours."},
]
MANUAL_METRICS = [m for m in METRICS if m["k"] != "qa"]
DEFAULT_WEIGHTS = {m["k"]: m["w"] for m in METRICS}
PASSING = 80.0
DASH = "\u2013"
MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]

# Weng and Kristine: always allowed to enter ratings, and the only ones who
# see Roster and Settings. Names match REVIEWER_NAMES in lib/constants.py.
MANAGERS = ["Weng Yee", "Kristine Lariosa"]

_NO_DB = "Database is not connected. Check the Supabase URL and key in Secrets."


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _norm(s) -> str:
    return (s or "").strip().lower()


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------
@st.cache_data(ttl=30, show_spinner=False)
def list_roster() -> list[dict]:
    c = db.get_client()
    if not c:
        return []
    try:
        return c.table("scorecard_roster").select("*").execute().data or []
    except Exception:
        return []


@st.cache_data(ttl=30, show_spinner=False)
def list_scores() -> list[dict]:
    c = db.get_client()
    if not c:
        return []
    try:
        return c.table("scorecard_scores").select("*").execute().data or []
    except Exception:
        return []


@st.cache_data(ttl=30, show_spinner=False)
def get_settings() -> dict:
    c = db.get_client()
    if not c:
        return {}
    try:
        rows = c.table("scorecard_settings").select("*").execute().data or []
        return {r["key"]: r.get("value") for r in rows}
    except Exception:
        return {}


def clear_cache() -> None:
    list_roster.clear()
    list_scores.clear()
    get_settings.clear()


def _write(fn) -> str | None:
    c = db.get_client()
    if not c:
        return _NO_DB
    try:
        fn(c)
        clear_cache()
        return None
    except Exception as e:  # noqa: BLE001
        return str(e)


def add_roster(fields: dict) -> str | None:
    return _write(lambda c: c.table("scorecard_roster").insert(fields).execute())


def update_roster(roster_id: str, fields: dict) -> str | None:
    return _write(lambda c: c.table("scorecard_roster").update(fields).eq("id", roster_id).execute())


def upsert_score(row: dict) -> str | None:
    return _write(lambda c: c.table("scorecard_scores").upsert(row, on_conflict="roster_id,month").execute())


def delete_score(roster_id: str, month: str) -> str | None:
    return _write(lambda c: c.table("scorecard_scores").delete().eq("roster_id", roster_id).eq("month", month).execute())


def set_setting(key: str, value) -> str | None:
    return _write(lambda c: c.table("scorecard_settings").upsert({"key": key, "value": value, "updated_at": _now()}).execute())


# ---------------------------------------------------------------------------
# Who is signed in, and what they may see or do
# ---------------------------------------------------------------------------
def signed_in() -> dict:
    ss = st.session_state
    return {
        "reviewer": ss.get("reviewer_name"),
        "team_lead": ss.get("team_lead_signed_in"),
        "agent": ss.get("agent_signed_in"),
    }


def is_manager() -> bool:
    return signed_in()["reviewer"] in MANAGERS


def entry_reviewers() -> list[str]:
    extra = get_settings().get("entry_reviewers") or []
    return sorted(set(MANAGERS) | set(extra))


def team_leads_can_enter() -> bool:
    return bool(get_settings().get("entry_team_leads"))


def can_enter_ratings() -> bool:
    who = signed_in()
    if who["reviewer"] and who["reviewer"] in entry_reviewers():
        return True
    return bool(who["team_lead"]) and team_leads_can_enter()


def qa_identity(member: dict, qa_agents: list[dict]) -> dict | None:
    """The QA account (agents row) linked to a roster member: by qa_agent_id,
    else by exact name, case ignored."""
    if member.get("qa_agent_id"):
        hit = next((a for a in qa_agents if str(a.get("id")) == str(member["qa_agent_id"])), None)
        if hit:
            return hit
    return next((a for a in qa_agents if _norm(a.get("name")) == _norm(member.get("name"))), None)


def team_roster(team_lead: dict, roster: list[dict], qa_agents: list[dict]) -> list[dict]:
    """A team lead's people: those the QA app assigns to them (agents.team_lead_id),
    plus anyone the roster lists with them as team lead."""
    ids = {str(a["id"]) for a in qa_agents if str(a.get("team_lead_id") or "") == str(team_lead["id"])}
    out = []
    for m in roster:
        q = qa_identity(m, qa_agents)
        if (q and str(q["id"]) in ids) or _norm(m.get("team_lead")) == _norm(team_lead.get("name")):
            out.append(m)
    return out


def visible_roster() -> list[dict]:
    """Roster members the signed-in person may see. Reviewers: everyone.
    Team lead: their team. Agent: themselves."""
    who = signed_in()
    roster = list_roster()
    qa_agents = db.list_agents()
    if who["reviewer"]:
        return roster
    seen, out = set(), []
    if who["team_lead"]:
        for m in team_roster(who["team_lead"], roster, qa_agents):
            seen.add(m["id"])
            out.append(m)
    if who["agent"]:
        for m in roster:
            q = qa_identity(m, qa_agents)
            if q and str(q["id"]) == str(who["agent"]["id"]) and m["id"] not in seen:
                out.append(m)
    return out


def own_member() -> dict | None:
    """The signed-in agent's own roster entry."""
    who = signed_in()
    if not who["agent"]:
        return None
    qa_agents = db.list_agents()
    for m in list_roster():
        q = qa_identity(m, qa_agents)
        if q and str(q["id"]) == str(who["agent"]["id"]):
            return m
    return None


# ---------------------------------------------------------------------------
# QA from this app's own audits
# ---------------------------------------------------------------------------
def qa_entries_for(member: dict, month: str | None = None) -> list[dict]:
    qa_agents = db.list_agents()
    q = qa_identity(member, qa_agents)
    names = {_norm(member.get("name"))}
    if q:
        names.add(_norm(q.get("name")))
    for alias in (member.get("qa_aliases") or "").split(","):
        if alias.strip():
            names.add(_norm(alias))
    names.discard("")
    qid = str(q["id"]) if q else None
    out = []
    for e in db.list_qa_entries():
        if e.get("is_test"):
            continue
        if not ((qid and str(e.get("agent_id") or "") == qid) or _norm(e.get("agent_name")) in names):
            continue
        if month and not str(e.get("qa_date") or "").startswith(month):
            continue
        out.append(e)
    return out


def qa_auto(member: dict, month: str):
    es = [e for e in qa_entries_for(member, month) if e.get("total_score") is not None]
    if not es:
        return None, 0
    return sum(float(e["total_score"]) for e in es) / len(es), len(es)


# ---------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------
def score_map() -> dict:
    return {(s["roster_id"], s["month"]): s for s in list_scores()}


def effective(member: dict, month: str, scores: dict | None = None) -> dict:
    scores = score_map() if scores is None else scores
    rec = scores.get((member["id"], month)) or {}
    out = {m["k"]: (float(rec[m["k"]]) if rec.get(m["k"]) is not None else None) for m in METRICS}
    auto, n = qa_auto(member, month)
    if out["qa"] is not None:
        src = "override"
    elif auto is not None:
        out["qa"], src = auto, "qa"
    else:
        src = None
    # Slack: a rating entered by hand wins; otherwise the House Rules figure, once switched on in that page.
    slack_src, slack_tally = ("override" if out["slack"] is not None else None), None
    settings = get_settings()
    if out["slack"] is None and settings.get("slack_auto_fill"):
        value, slack_tally = house_rules.auto_slack(member["id"], month, settings)
        if value is not None:
            out["slack"], slack_src = value, "house_rules"
    out.update(slack_source=slack_src, slack_tally=slack_tally)
    imported = rec.get("overall_imported")
    if src == "override" and rec.get("source"):
        src = "imported"
    out.update(qa_source=src, qa_auto=auto, qa_count=n, weights=rec.get("weights") or DEFAULT_WEIGHTS,
               notes=rec.get("notes"), has_entry=bool(rec),
               imported=float(imported) if imported is not None else None, source=rec.get("source"))
    return out


def overall(eff: dict | None):
    if not eff:
        return None
    w = eff.get("weights") or DEFAULT_WEIGHTS
    total = 0.0
    for m in METRICS:
        v = eff.get(m["k"])
        if v is None:
            # Months loaded from an older sheet (e.g. CC DATA BANK) keep that sheet's overall
            # until all five ratings are entered here.
            return eff.get("imported")
        total += float(v) * float(w.get(m["k"], m["w"])) / 100
    return total


def fmt(v, d=2) -> str:
    try:
        return DASH if v is None or v != v else f"{float(v):.{d}f}%"
    except (TypeError, ValueError):
        return DASH


def status(v, eff=None) -> str:
    if v is None:
        if eff and any(eff.get(m["k"]) is not None for m in METRICS):
            return "Incomplete"
        return "Not scored"
    return "Pass" if v >= PASSING else "Below passing"


def month_label(m: str) -> str:
    y, mm = m.split("-")
    return f"{MONTHS[int(mm) - 1]} {y}"


def quarter_months(m: str) -> list[str]:
    y, mm = map(int, m.split("-"))
    q = (mm - 1) // 3
    return [f"{y}-{q * 3 + i + 1:02d}" for i in range(3)]


def quarter_label(m: str) -> str:
    y, mm = map(int, m.split("-"))
    return f"Q{(mm - 1) // 3 + 1} of {y}"


# ---------------------------------------------------------------------------
# Shared UI
# ---------------------------------------------------------------------------
_CSS = """
<style>
.sc-sheet{border:1px solid #D7E1EC;border-radius:12px;overflow:hidden;background:#fff;margin-bottom:1rem}
.sc-head{display:grid;grid-template-columns:1.6fr 1fr;border-bottom:1px solid #D7E1EC}
.sc-head .t{padding:18px 20px;border-right:1px solid #D7E1EC}
.sc-head .t h3{margin:0 0 6px;padding:0}
.sc-head .t p{margin:0;color:#4A5B70}
.sc-meta{display:grid;grid-template-columns:auto 1fr;font-size:.9rem}
.sc-meta div{padding:5px 12px;border-bottom:1px solid #E8EEF5}
.sc-meta div:nth-child(odd){font-weight:600;color:#4A5B70}
.sc-meta .nm{font-size:1.05rem;font-weight:700;color:#1C3A5E}
.sc-tbl{width:100%;border-collapse:collapse;font-size:.9rem}
.sc-tbl th{background:#E8F0F9;text-align:left;padding:9px 14px;font-size:.72rem;text-transform:uppercase;letter-spacing:.05em;color:#1C3A5E}
.sc-tbl td{padding:10px 14px;border-top:1px solid #E8EEF5;vertical-align:top}
.sc-tbl .n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.sc-src{display:inline-block;margin-top:4px;font-size:.72rem;font-weight:600;padding:1px 8px;border-radius:99px}
.sc-src.auto{background:#DCF1E5;color:#1F6B44}.sc-src.man{background:#E8F0F9;color:#2D5F8F}
.sc-total td{background:#1C3A5E;color:#fff;font-weight:700}
.sc-chip{display:inline-block;padding:2px 10px;border-radius:999px;font-size:.75rem;font-weight:700;text-transform:uppercase}
.sc-chip.pass{background:#DCF1E5;color:#1F6B44}.sc-chip.fail{background:#FBE6E8;color:#A3283A}
.sc-chip.none{background:#EEF1F5;color:#4A5B70}.sc-chip.part{background:#F6ECD2;color:#7A5300}
@media (max-width:760px){.sc-head{grid-template-columns:1fr}.sc-head .t{border-right:0}}
</style>
"""


def inject_css() -> None:
    st.markdown(_CSS, unsafe_allow_html=True)


def chip(v, eff=None) -> str:
    s = status(v, eff)
    cls = {"Pass": "pass", "Below passing": "fail", "Incomplete": "part"}.get(s, "none")
    return f'<span class="sc-chip {cls}">{s}</span>'


def month_picker(page: str) -> str:
    """Month and year pickers, defaulting to last month. The choice is kept in
    session state, so it carries from page to page; `page` keeps each page's
    widgets apart."""
    ss = st.session_state
    today = date.today()
    if "sc_month" not in ss:
        prev = date(today.year - (today.month == 1), (today.month - 2) % 12 + 1, 1)
        ss["sc_month"] = (prev.year, prev.month)
    y, m = ss["sc_month"]
    years = list(range(2025, today.year + 2))
    if y not in years:
        years.append(y)
    c1, c2 = st.columns([3, 2])
    name = c1.selectbox("Review month", MONTHS, index=m - 1, key=f"sc_{page}_mname")
    year = c2.selectbox("Year", years, index=years.index(y), key=f"sc_{page}_myear")
    ss["sc_month"] = (year, MONTHS.index(name) + 1)
    return f"{year}-{MONTHS.index(name) + 1:02d}"


def render_scorecard(member: dict, month: str, scores: dict | None = None) -> None:
    import altair as alt
    import pandas as pd

    scores = score_map() if scores is None else scores
    eff = effective(member, month, scores)
    s = overall(eff)
    w = eff["weights"]
    e = html.escape
    body = ""
    for m in METRICS:
        rt = eff[m["k"]]
        wt = float(w.get(m["k"], m["w"]))
        sc = rt * wt / 100 if rt is not None else None
        if m["k"] == "qa":
            if eff["qa_source"] == "qa":
                n = eff["qa_count"]
                src = f'<br><span class="sc-src auto">QA section, average of {n} audit{"s" if n != 1 else ""}</span>'
            elif eff["qa_source"] == "imported":
                src = f'<br><span class="sc-src man">Imported from {e(eff["source"])}</span>'
            elif eff["qa_source"] == "override":
                src = '<br><span class="sc-src man">Entered by manager</span>'
            else:
                src = '<br><span class="sc-src man">No QA audits this month</span>'
        elif m["k"] == "slack" and eff["slack_source"] == "house_rules":
            t = eff["slack_tally"]
            counted = t["on_time"] + t["late"] + t["missed"]
            src = f'<br><span class="sc-src auto">House Rules, {t["on_time"]} of {counted} on time</span>'
        elif eff.get("source") and rt is not None:
            src = f'<br><span class="sc-src man">Imported from {e(eff["source"])}</span>'
        elif eff.get("source"):
            src = '<br><span class="sc-src man">Not recorded in the sheet</span>'
        else:
            src = '<br><span class="sc-src man">Entered by manager</span>'
        pending = "Not recorded" if eff.get("source") else "Pending"
        body += (f'<tr><td><strong>{e(m["name"])}</strong>{src}</td><td>{e(m["desc"])}</td>'
                 f'<td class="n">{wt:.0f}%</td><td class="n">{fmt(rt, 1) if rt is not None else pending}</td>'
                 f'<td class="n">{fmt(sc)}</td></tr>')
    notes = (f'<div style="padding:12px 20px;border-top:1px solid #E8EEF5"><strong>Notes</strong>'
             f'<div style="white-space:pre-wrap">{e(eff["notes"])}</div></div>') if eff.get("notes") else ""
    st.markdown(f"""
<div class="sc-sheet">
  <div class="sc-head">
    <div class="t"><h3>Zevo Customer Support Scorecard</h3>
      <p>This scorecard is used to track agent performance against established parameters and serves as a basis
      for quarterly performance reviews.</p></div>
    <div class="sc-meta">
      <div>Name</div><div class="nm">{e(member["name"])}</div>
      <div>Company</div><div>Zevo</div>
      <div>Team</div><div>{e(member.get("team") or DASH)}</div>
      <div>Team Lead</div><div>{e(member.get("team_lead") or DASH)}</div>
      <div>Review Month</div><div>{month_label(month)}</div>
      <div>Review Quarter</div><div>{quarter_label(month)}</div>
    </div>
  </div>
  <div style="overflow-x:auto"><table class="sc-tbl">
    <thead><tr><th>Category</th><th>Description</th><th class="n">Weight</th><th class="n">Rating</th><th class="n">Score</th></tr></thead>
    <tbody>{body}<tr class="sc-total"><td colspan="4" style="text-align:right">TOTAL</td><td class="n">{fmt(s)}</td></tr></tbody>
  </table></div>
  <div style="padding:12px 20px;background:#F4F7FC;display:flex;flex-wrap:wrap;gap:24px;justify-content:flex-end;align-items:center">
    <span><strong>Overall score</strong> {fmt(s)}</span>
    <span><strong>Passing score</strong> {PASSING:.2f}%</span>
    {chip(s, eff)}
  </div>
  {notes}
</div>""", unsafe_allow_html=True)
    if eff.get("imported") is not None and any(eff.get(m["k"]) is None for m in METRICS):
        st.caption(f"Overall score imported from {eff['source'] or 'an older sheet'}, as reported at the time. "
                   "Ratings it didn't record show as Not recorded. Entering all five here replaces it.")
    elif s is None and eff["qa"] is not None:
        st.caption("QA is in. The overall score appears once the other four ratings for this month are entered.")

    left, right = st.columns(2)
    with left:
        st.subheader(f"{quarter_label(month)} rollup")
        qms = quarter_months(month)
        qvals = [overall(effective(member, qm, scores)) for qm in qms]
        got = [v for v in qvals if v is not None]
        qavg = sum(got) / len(got) if got else None
        qdf = pd.DataFrame({"Month": [month_label(x) for x in qms] + ["Quarter average"],
                            "Overall": qvals + [qavg],
                            "Status": [status(v) for v in qvals] + [status(qavg) if got else ""]})
        st.dataframe(qdf, hide_index=True, use_container_width=True,
                     column_config={"Overall": st.column_config.NumberColumn(format="%.2f%%")})
        st.caption(f"Average of {len(got)} of 3 fully scored months.")
    with right:
        st.subheader("Last 12 months")
        y, mm = map(int, month.split("-"))
        idx = y * 12 + mm - 1
        rows = []
        for i in range(11, -1, -1):
            hm = f"{(idx - i) // 12}-{(idx - i) % 12 + 1:02d}"
            ef = effective(member, hm, scores)
            if ef["has_entry"] or ef["qa"] is not None or ef["slack_source"]:
                rows.append({"Month": month_label(hm), "key": hm, "Overall": overall(ef), "QA": ef["qa"]})
        if not rows:
            st.caption("No months scored yet.")
        else:
            long = pd.DataFrame(rows).melt(id_vars=["Month", "key"], value_vars=["Overall", "QA"],
                                           var_name="Measure", value_name="Score").dropna()
            line = alt.Chart(long).mark_line(point=True).encode(
                x=alt.X("Month:N", sort=alt.SortField("key"), title=None),
                y=alt.Y("Score:Q", scale=alt.Scale(domain=[0, 100]), title="%"),
                color=alt.Color("Measure:N", scale=alt.Scale(domain=["Overall", "QA"], range=["#1C3A5E", "#4A90C4"])),
                tooltip=["Month", "Measure", alt.Tooltip("Score:Q", format=".2f")])
            rule = alt.Chart(pd.DataFrame({"y": [PASSING]})).mark_rule(strokeDash=[4, 4], color="#A3283A").encode(y="y:Q")
            st.altair_chart(line + rule, use_container_width=True)
            st.caption(f"Dashed line marks the {PASSING:.0f}% passing score.")

    audits = qa_entries_for(member, month)
    if audits:
        with st.expander(f"QA audits in {month_label(month)} ({len(audits)})"):
            adf = pd.DataFrame([{"Date": a.get("qa_date"), "Score": a.get("total_score"), "Result": a.get("result"),
                                 "Channel": a.get("channel") or "Chat"}
                                for a in sorted(audits, key=lambda a: str(a.get("qa_date")))])
            st.dataframe(adf, hide_index=True, use_container_width=True)
            st.caption("Remarks, sign-off and disputes are in the QA section.")


def page_title(text: str, caption: str | None = None) -> None:
    st.markdown(f"<h1 style='margin-bottom:0'>{html.escape(text)}</h1>", unsafe_allow_html=True)
    if caption:
        st.caption(caption)
