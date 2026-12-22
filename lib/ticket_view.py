"""Shared "open ticket" view: badges, transcript, actions, QA form.

Used by both the Quick Sample page and the Weekly QA Batch page so the two
stay in sync.
"""

from __future__ import annotations

import streamlit as st

from lib import db
from lib.call_media import render_call_media
from lib.constants import is_excluded_agent_name
from lib.intercom_client import IntercomError, build_transcript, conversation_url, get_contact
from lib.qa_form import render as render_qa_form
from lib.user_notes import render_user_notes
from lib.ui import fmt_date_short, render_badges, render_transcript


def _spam_flag_notes(transcript_entries: list[dict]) -> list[dict]:
    """Internal notes that mention "spam" — surfaced as a warning so a
    reviewer doesn't spend time scoring a ticket like a marketing email as a
    real support conversation."""
    return [
        e
        for e in transcript_entries
        if e.get("kind") == "msg" and e.get("is_note") and "spam" in (e.get("body") or "").lower()
    ]


def guest_names(convo: dict) -> list[str]:
    """The guest's name and email from their Intercom profile, e.g.
    "James Kuminecz · james@example.com" (just whichever exists if one is
    missing, or the phone number if neither is)."""
    names = []
    for c in ((convo.get("contacts") or {}).get("contacts") or []):
        if not c.get("id"):
            continue
        try:
            p = get_contact(c["id"])
        except IntercomError:
            continue
        name, email = p.get("name"), p.get("email")
        if name and email:
            n = f"{name} · {email}"
        else:
            n = name or email or p.get("phone")
        if n and n not in names:
            names.append(n)
    return names


def learn_agents_from_conversation(convo: dict) -> dict:
    """Upserts any admin authors into the agents table and returns {id: name}."""
    seen = {}
    src_author = (convo.get("source") or {}).get("author") or {}
    if src_author.get("type") == "admin" and src_author.get("id") and src_author.get("name"):
        seen[src_author["id"]] = src_author["name"]
    for p in ((convo.get("conversation_parts") or {}).get("conversation_parts")) or []:
        a = p.get("author") or {}
        if a.get("type") == "admin" and a.get("id") and a.get("name"):
            seen[a["id"]] = a["name"]
    for aid, name in seen.items():
        if not is_excluded_agent_name(name):
            db.upsert_agent(aid, name)
    return seen


def render_ticket(
    convo: dict,
    ticket_url: str,
    on_pick_another=None,
    default_escalated: bool = False,
    force_phone: bool = False,
    evaluator_mode: bool = False,
    show_form: bool = True,
    form_note: str = "",
    default_submitted_by: str | None = None,
    agent_override: str | None = None,
) -> None:
    """agent_override: the agent to pre-fill on the audit form instead of
    Intercom's assignee (the Phone Queue passes its corrected agent name).

    force_phone: the ticket came from the Phone Queue, so the audit form is
    locked to the phone rubric. evaluator_mode: a phone evaluator (no Intercom
    access, no reviewer tools) is looking at it, so the Intercom link and the
    Mark reviewed button are left out."""
    ticket_id = str(convo["id"])
    reviewed_map = db.list_reviewed()
    is_reviewed = ticket_id in reviewed_map
    title = (convo.get("custom_attributes") or {}).get("AI Title") or convo.get("title") or f"Conversation #{ticket_id}"

    transcript_entries = build_transcript(convo)
    spam_notes = _spam_flag_notes(transcript_entries)
    if spam_notes:
        flaggers = sorted({(e.get("author") or {}).get("name") or "Someone" for e in spam_notes})
        st.error(
            f"**{', '.join(flaggers)}** flagged this conversation as spam in an internal note — "
            "likely not a real support ticket. Consider skipping it rather than scoring it.",
            icon="🚫",
        )

    render_badges(convo, is_reviewed)
    st.header(title)
    guest = guest_names(convo)
    if guest:
        st.markdown(f"**Guest:** {', '.join(guest)}")

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Ticket", f"#{ticket_id}")
    m2.metric("Opened", fmt_date_short(convo.get("created_at")))
    m3.metric("Parts", (convo.get("statistics") or {}).get("count_conversation_parts", 0))
    m4.metric("Reopens", (convo.get("statistics") or {}).get("count_reopens", 0))

    if not evaluator_mode:
        a1, a2, a3 = st.columns([1, 1, 3])
        a1.link_button("Open in Intercom ↗", ticket_url or conversation_url(ticket_id))
        if on_pick_another and a2.button("Pick another", key=f"again_{ticket_id}"):
            on_pick_another()
            st.rerun()
        if is_reviewed:
            a3.button("Marked reviewed", disabled=True, key=f"reviewed_disabled_{ticket_id}")
        else:
            if a3.button("Mark reviewed", key=f"reviewed_{ticket_id}"):
                db.mark_reviewed(ticket_id, title, convo.get("state", ""), conversation_url(ticket_id))
                db.clear_cache()
                st.rerun()

    # Any ticket with a phone call on it gets the recording and transcript,
    # fetched by the app from Intercom, so they can be reviewed without
    # opening Intercom.
    render_call_media(ticket_id)

    with st.expander(f"💬 Conversation ({len(transcript_entries)} messages)", expanded=False):
        render_transcript(transcript_entries)

    render_user_notes(convo, evaluator_mode=evaluator_mode)

    seen = learn_agents_from_conversation(convo)
    if not show_form:
        if form_note:
            st.info(form_note)
        return
    guessed_agent = agent_override or next(
        (n for aid, n in seen.items() if str(aid) == str(convo.get("admin_assignee_id"))), ""
    )
    render_qa_form(
        convo,
        ticket_url or conversation_url(ticket_id),
        guessed_agent,
        default_escalated=default_escalated,
        force_phone=force_phone,
        default_submitted_by=default_submitted_by,
    )
