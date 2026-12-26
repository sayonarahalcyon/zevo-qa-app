"""Scorecard · Roster (Weng and Kristine): who gets a scorecard, their team and
team lead, and which QA account their QA comes from."""

import pandas as pd
import streamlit as st

from lib import db, ui
from lib import scorecard as sc

st.set_page_config(page_title="Roster · ZEVO Performance Hub", page_icon=":material/insights:", layout="wide")
ui.inject_style()

if not sc.is_manager():
    st.error("Roster is for Weng and Kristine.")
    st.stop()

sc.page_title("Roster", "Who gets a scorecard, and which QA account their QA comes from")

qa_agents = sorted([a for a in db.list_agents() if a.get("name")], key=lambda a: a["name"].lower())
qa_choice = {"": "(match by name)"} | {str(a["id"]): a["name"] for a in qa_agents}
roster = sc.list_roster()

st.subheader("Add someone")
with st.form("sc_add", clear_on_submit=True):
    c1, c2, c3, c4 = st.columns(4)
    name = c1.text_input("Name")
    team = c2.text_input("Team", value="Garron's Angels")
    lead = c3.text_input("Team lead")
    qid = c4.selectbox("QA account", list(qa_choice), format_func=lambda k: qa_choice[k])
    if st.form_submit_button("Add", type="primary"):
        if not name.strip():
            st.error("Enter a name.")
        else:
            err = sc.add_roster({"name": name.strip(), "team": team.strip(), "team_lead": lead.strip(),
                                 "active": True, "qa_agent_id": qid or None})
            if err:
                st.error(f"Could not add: {err}")
            else:
                st.toast(f"Added {name.strip()}")
                st.rerun()

st.subheader("Current roster")
if not roster:
    st.caption("Nobody yet. Add the first person above.")
    st.stop()


def linked(m):
    q = sc.qa_identity(m, qa_agents)
    return q["name"] if q else "Not linked"


by_id = {m["id"]: m for m in roster}
df = pd.DataFrame([{"id": m["id"], "Name": m["name"], "Team": m.get("team") or "", "Team lead": m.get("team_lead") or "",
                    "QA account": linked(m), "Old QA names": m.get("qa_aliases") or "",
                    "Active": bool(m.get("active", True))}
                   for m in sorted(roster, key=lambda m: (not m.get("active", True), m["name"].lower()))])
edited = st.data_editor(
    df, hide_index=True, use_container_width=True, disabled=["id", "QA account"], key="sc_roster_editor",
    column_config={"id": None, "Old QA names": st.column_config.TextColumn(
        help="Comma-separated names this person was logged under in older QA audits, so those audits count too.")},
)
if st.button("Save roster changes"):
    changed, errors = 0, []
    for _, row in edited.iterrows():
        orig = by_id[row["id"]]
        new = {"name": str(row["Name"]).strip(), "team": str(row["Team"]).strip(),
               "team_lead": str(row["Team lead"]).strip(), "qa_aliases": str(row["Old QA names"]).strip() or None,
               "active": bool(row["Active"])}
        if not new["name"]:
            continue
        diff = {}
        for k, v in new.items():
            cur = orig.get(k)
            cur = (True if cur is None else bool(cur)) if k == "active" else (cur or None) if k == "qa_aliases" else (cur or "")
            if cur != v:
                diff[k] = v
        if diff:
            err = sc.update_roster(row["id"], diff)
            if err:
                errors.append(f"{new['name']}: {err}")
            else:
                changed += 1
    for e in errors:
        st.error(e)
    if not errors:
        st.toast(f"Updated {changed} people" if changed else "No changes to save")
        st.rerun()

with st.expander("Change someone's QA account"):
    names = {m["id"]: m["name"] for m in sorted(roster, key=lambda m: m["name"].lower())}
    rid = st.selectbox("Person", list(names), format_func=lambda i: names[i], key="sc_link_person")
    cur = str(by_id[rid].get("qa_agent_id") or "")
    keys = list(qa_choice)
    new_qid = st.selectbox("QA account", keys, index=keys.index(cur) if cur in keys else 0,
                           format_func=lambda k: qa_choice[k], key=f"sc_link_qa_{rid}")
    if st.button("Save QA account", key="sc_link_save"):
        err = sc.update_roster(rid, {"qa_agent_id": new_qid or None})
        st.error(f"Could not save: {err}") if err else st.rerun()

st.caption("QA account decides which QA audits count and which login opens the person's scorecard. "
           "Uncheck Active to drop someone from lists; their history is kept.")
