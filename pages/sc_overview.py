"""Scorecard · Team overview: every visible roster member for one month.
Reviewers see everyone; a team lead sees their own team."""

import pandas as pd
import streamlit as st

from lib import scorecard as sc
from lib import ui

st.set_page_config(page_title="Team overview · ZEVO Performance Hub", page_icon=":material/insights:", layout="wide")
ui.inject_style()
sc.inject_css()

who = sc.signed_in()
scope = "All agents" if who["reviewer"] else f"{who['team_lead']['name']}'s team" if who["team_lead"] else ""

top_l, top_r = st.columns([3, 2])
with top_l:
    sc.page_title("Team overview", f"Scorecard · {scope}")
with top_r:
    month = sc.month_picker("ov")

roster = [m for m in sc.visible_roster() if m.get("active", True)]
if who["reviewer"]:
    leads = sorted({m.get("team_lead") for m in roster if m.get("team_lead")})
    lead = st.selectbox("Team lead", ["All team leads"] + leads, key="sc_ov_lead")
    if lead != "All team leads":
        roster = [m for m in roster if m.get("team_lead") == lead]

if not roster:
    st.info("No agents to show yet." + (" Add them in Roster." if sc.is_manager() else ""))
    st.stop()

scores = sc.score_map()
rows = []
for m in sorted(roster, key=lambda m: m["name"].lower()):
    ef = sc.effective(m, month, scores)
    s = sc.overall(ef)
    row = {"Agent": m["name"], "Team lead": m.get("team_lead") or ""}
    for mt in sc.METRICS:
        row[f"{mt['short']} ({mt['w']}%)"] = ef[mt["k"]]
    row["QA audits"] = ef["qa_count"]
    row["Overall"] = s
    row["Status"] = sc.status(s, ef)
    rows.append(row)
df = pd.DataFrame(rows).sort_values(["Overall", "QA (60%)"], ascending=False, na_position="last")

scored = df["Overall"].dropna()
passing = int((scored >= sc.PASSING).sum())
k1, k2, k3, k4 = st.columns(4)
k1.metric("Agents", len(df))
k2.metric("QA in from QA section", f"{int(df['QA (60%)'].notna().sum())} / {len(df)}")
k3.metric("Fully scored", f"{len(scored)} / {len(df)}")
k4.metric("Below passing", len(scored) - passing)

pct = [c for c in df.columns if c.endswith("%)")] + ["Overall"]
st.dataframe(df, hide_index=True, use_container_width=True,
             column_config={c: st.column_config.NumberColumn(c, format="%.2f%%") for c in pct})
st.caption(f"{sc.month_label(month)}. QA fills in from the QA section (monthly average of non-test audits) unless a "
           "manager entered it. Overall = sum of weight × rating, shown once all five ratings are in. "
           f"Passing score {sc.PASSING:.0f}%.")
