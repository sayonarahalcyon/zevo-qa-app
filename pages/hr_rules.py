"""Slack House Rules: announcement acknowledgements and the Slack rating.
Agents see their own, team leads their team, reviewers everyone. Weng and
Kristine can also correct records and change the setup."""

from datetime import datetime, timedelta

import pandas as pd
import streamlit as st

from lib import house_rules as hr
from lib import scorecard as sc
from lib import ui

st.set_page_config(page_title="Slack House Rules · ZEVO Performance Hub", page_icon=":material/forum:", layout="wide")
ui.inject_style()

who = sc.signed_in()
author = who["reviewer"] or ""
manager = sc.is_manager()

top_l, top_r = st.columns([3, 2])
with top_l:
    sc.page_title("Slack House Rules", "React to each announcement with any emoji within 72 hours")
with top_r:
    month = sc.month_picker("hr")

if not hr.is_set_up():
    st.info("Tracking isn't set up yet. It starts once the database tables are created and the Slack app is installed."
            if manager else "Tracking isn't set up yet.")
    st.stop()

settings = sc.get_settings()
start = hr.score_from(settings)
roster = sorted([m for m in sc.visible_roster() if m.get("active", True)], key=lambda m: m["name"].lower())
everyone = sorted(sc.list_roster(), key=lambda m: m["name"].lower())
member_name = {m["id"]: m["name"] for m in everyone}
channels = {c["id"]: c for c in hr.table("slack_channels", "id")}
users = {u["user_id"]: u["name"] for u in hr.table("slack_users", "user_id")}
links = {i["roster_id"]: i for i in hr.table("slack_identities", "roster_id")}
data = hr.month_data(month)
rows = hr.month_rows(month)
visible_ids = {m["id"] for m in roster}
rows = [r for r in rows if r["roster_id"] in visible_ids]

if month < start[:7]:
    st.caption(f"Scoring starts {start}. {sc.month_label(month)} is shown for reference only.")


def when(ts) -> str:
    return hr.parse(ts).astimezone(hr.TZ).strftime("%b %d, %I:%M %p CT")


def channel_name(cid) -> str:
    return "#" + channels.get(cid, {}).get("name", cid)


def post_label(p) -> str:
    return f"{when(p['posted_at'])} · {channel_name(p['channel_id'])} · {(p.get('excerpt') or '')[:60]}"


def person_table(person_rows) -> None:
    if not person_rows:
        st.caption("No announcements for this person this month.")
        return
    df = pd.DataFrame([{
        "Posted": when(r["post"]["posted_at"]), "Channel": channel_name(r["post"]["channel_id"]),
        "Announcement": r["post"].get("excerpt") or "", "Result": hr.LABEL[r["result"]],
        "Reacted": when(r["reaction"]["reacted_at"]) if (r["reaction"] or {}).get("reacted_at")
        else ("Time unknown" if r["reaction"] else ""),
        "Note": (r["override"] or {}).get("reason", ""), "Open": r["post"].get("link") or None,
    } for r in sorted(person_rows, key=lambda r: r["post"]["posted_at"], reverse=True)])
    st.dataframe(df, hide_index=True, use_container_width=True,
                 column_config={"Open": st.column_config.LinkColumn(display_text="Slack")})


def summary() -> None:
    out = []
    for m in roster:
        t = hr.tally([r for r in rows if r["roster_id"] == m["id"]])
        out.append({"Name": m["name"], "Rating": hr.rating(t), **{hr.LABEL[k]: t[k] for k in hr.LABEL},
                    "Slack account": users.get(links.get(m["id"], {}).get("user_id"), "Not linked")})
    st.dataframe(pd.DataFrame(out), hide_index=True, use_container_width=True,
                 column_config={"Rating": st.column_config.NumberColumn(format="%.2f%%")})
    st.caption("Rating = on time ÷ (on time + late + missed). Exempt, still open and can't verify are left out. "
               "A rating with posts still open is provisional.")


def person_view() -> None:
    names = {m["id"]: m["name"] for m in roster}
    if not names:
        st.caption("No scorecard is linked to your sign-in yet.")
        return
    rid = next(iter(names)) if len(names) == 1 else st.selectbox(
        "Person", list(names), format_func=lambda i: names[i], key="hr_person")
    mine = [r for r in rows if r["roster_id"] == rid]
    t = hr.tally(mine)
    a, b, c, d = st.columns(4)
    a.metric("Rating so far" if t[hr.PENDING] else "Rating", sc.fmt(hr.rating(t)))
    b.metric("On time", t[hr.ON_TIME])
    c.metric("Late or missed", t[hr.LATE] + t[hr.MISSED])
    d.metric("Still open", t[hr.PENDING])
    if rid not in links:
        st.warning("No Slack account is linked to this person, so nothing can be recorded for them.")
    person_table(mine)
    if manager and rid in links:
        corrections(rid, mine)


def corrections(rid, mine) -> None:
    uid = links[rid]["user_id"]
    with st.expander("Correct one result"):
        if not mine:
            st.caption("Nothing to correct this month.")
        else:
            by_key = {f"{r['post']['channel_id']}|{r['post']['ts']}": r for r in mine}
            with st.form("hr_fix", clear_on_submit=True):
                key = st.selectbox("Announcement", list(by_key), format_func=lambda k: post_label(by_key[k]["post"]))
                result = st.radio("Result", [hr.EXEMPT, hr.ON_TIME, hr.MISSED, "undo"], horizontal=True,
                                  format_func=lambda k: "Remove my correction" if k == "undo" else hr.LABEL[k])
                reason = st.text_input("Reason")
                if st.form_submit_button("Save"):
                    p = by_key[key]["post"]
                    if result == "undo":
                        err = hr.remove_override(p["channel_id"], p["ts"], uid)
                    elif not reason.strip():
                        err = "Enter a reason."
                    else:
                        err = hr.save_overrides([{"channel_id": p["channel_id"], "ts": p["ts"], "user_id": uid,
                                                  "result": result, "reason": reason.strip(), "made_by": author}])
                    st.error(err) if err else st.rerun()
    with st.expander("Mark leave (exempt every post in a date range)"):
        with st.form("hr_leave", clear_on_submit=True):
            today = datetime.now(hr.TZ).date()
            a, b = st.columns(2)
            first = a.date_input("From", value=today - timedelta(days=1))
            last = b.date_input("To", value=today)
            if st.form_submit_button("Exempt these posts"):
                hit = [r["post"] for r in mine
                       if first <= hr.parse(r["post"]["posted_at"]).astimezone(hr.TZ).date() <= last]
                if not hit:
                    st.error("No announcements in that range for the month shown.")
                else:
                    err = hr.save_overrides([{"channel_id": p["channel_id"], "ts": p["ts"], "user_id": uid,
                                              "result": hr.EXEMPT, "reason": f"Leave {first} to {last}",
                                              "made_by": author} for p in hit])
                    st.error(err) if err else st.rerun()


def announcements() -> None:
    posts = sorted(data["posts"], key=lambda p: p["posted_at"], reverse=True)
    show = st.radio("Show", ["counted", "review", "excluded"], horizontal=True, key="hr_show",
                    format_func={"counted": "Counted", "review": "Tagged posts to review",
                                 "excluded": "Excluded"}.get)
    posts = [p for p in posts if p["status"] == show]
    if not posts:
        st.caption("Nothing here for this month.")
        return
    df = pd.DataFrame([{"Posted": when(p["posted_at"]), "Channel": channel_name(p["channel_id"]),
                        "From": users.get(p.get("author_id"), ""), "Announcement": p.get("excerpt") or "",
                        "Note": p.get("status_note") or "", "Open": p.get("link") or None} for p in posts])
    st.dataframe(df, hide_index=True, use_container_width=True,
                 column_config={"Open": st.column_config.LinkColumn(display_text="Slack")})
    if manager:
        by_key = {f"{p['channel_id']}|{p['ts']}": p for p in posts}
        key = st.selectbox("Change one", list(by_key), format_func=lambda k: post_label(by_key[k]), key=f"hr_one_{show}")
        new, label = ("excluded", "Not an announcement: exclude it") if show == "counted" else ("counted", "Count it")
        if st.button(label, key=f"hr_btn_{show}"):
            err = hr.set_post_status(by_key[key], new, author)
            st.error(err) if err else st.rerun()


def accounts() -> None:
    st.caption("Exact name matches link themselves. Link everyone else here, or nothing is recorded for them.")
    st.dataframe(pd.DataFrame([{"Name": m["name"],
                                "Slack account": users.get(links.get(m["id"], {}).get("user_id"), "Not linked")}
                               for m in roster]), hide_index=True, use_container_width=True)
    if not manager:
        return
    if not users:
        st.info("The Slack name list fills after the first sync.")
        return
    choices = [""] + sorted(users, key=lambda u: users[u].lower())
    rid = st.selectbox("Person", [m["id"] for m in roster], format_func=member_name.get, key="hr_link_person")
    cur = links.get(rid, {}).get("user_id", "")
    uid = st.selectbox("Slack account", choices, index=choices.index(cur) if cur in choices else 0,
                       format_func=lambda u: f"{users[u]} ({u})" if u else "Not linked", key=f"hr_link_{rid}")
    if st.button("Save link", key="hr_link_save") and uid != cur:
        err = hr.link_account(rid, uid or None)
        st.error(f"Could not save (is that account already linked to someone else?): {err}") if err else st.rerun()


def setup() -> None:
    st.subheader("Channels")
    st.dataframe(pd.DataFrame([{
        "Channel": "#" + c["name"],
        "Counts": {"all": "Every new post", "leaders": "Posts from the people below",
                   "tagged": "Posts from the people below; @customer-care posts wait for review"}[c["rule"]],
        "Last sync": when(c["last_synced_at"]) if c.get("last_synced_at") else "Never",
        "Problem": c.get("last_error") or ""} for c in channels.values()]), hide_index=True, use_container_width=True)

    st.subheader("Whose posts count")
    listed = {a["user_id"]: a["name"] for a in hr.table("slack_authors", "user_id")}
    st.write(", ".join(sorted(listed.values())) or "Nobody yet.")
    if not manager:
        return
    if users:
        a, b = st.columns(2)
        add = a.selectbox("Add someone", [""] + sorted(set(users) - set(listed), key=lambda u: users[u].lower()),
                          format_func=lambda u: users.get(u, ""), key="hr_add_author")
        if a.button("Add", key="hr_add_btn") and add:
            err = hr.set_author(add, users[add], True)
            st.error(err) if err else st.rerun()
        drop = b.selectbox("Remove someone", [""] + list(listed), format_func=lambda u: listed.get(u, ""),
                           key="hr_drop_author")
        if b.button("Remove", key="hr_drop_btn") and drop:
            err = hr.set_author(drop, listed[drop], False)
            st.error(err) if err else st.rerun()

    st.subheader("Scorecard")
    on = bool(settings.get("slack_auto_fill"))
    new = st.toggle("Fill the Slack rating in scorecards from this page", value=on, key="hr_auto")
    st.caption(f"Applies to months from {start[:7]}. A rating entered by hand still wins. Turn this on after you have "
               "checked a sample of results against Slack. A month fills once none of its posts are still open.")
    if new != on:
        err = sc.set_setting("slack_auto_fill", new)
        st.error(f"Could not save: {err}") if err else st.rerun()


if who["reviewer"]:
    t1, t2, t3, t4, t5 = st.tabs(["Ratings", "By person", "Announcements", "Slack accounts", "Setup"])
    with t1:
        summary()
    with t2:
        person_view()
    with t3:
        announcements()
    with t4:
        accounts()
    with t5:
        setup()
elif who["team_lead"]:
    t1, t2 = st.tabs(["Ratings", "By person"])
    with t1:
        summary()
    with t2:
        person_view()
else:
    person_view()
