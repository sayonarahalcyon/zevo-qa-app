"""View as: Weng sees the hub exactly as an agent, a team lead, Erwin or
Kristine sees it, to check what each person gets.

Only Weng can start it (OWNER). While it's on:
  - the hub runs as that person: their menu, their pages, their data
  - nothing is saved: lib/db.get_client() hands out a read-only client, and
    Slack posts and the Google Sheets backup are skipped, so Weng can't
    file, sign, rate or audit anything as someone else
  - nothing is added to the sign-in activity log under their name
  - a banner on every page says who she's viewing as, with Back to Weng
Reloading the page also ends it: the browser signs Weng back in as herself.
"""

from __future__ import annotations

import streamlit as st

OWNER = "Weng Yee"
KEY = "hub_view_as"
JUMP = "_hub_view_as_jump"  # tells app.py to open the new menu's first page
IDENTITY_KEYS = ("reviewer_name", "team_lead_signed_in", "agent_signed_in")
# The QA pages' own "view as" pickers and activity markers: cleared on the way in and out.
SIDE_KEYS = ("agent_view_as_name", "tl_view_as_name", "_activity_view_as", "_activity_view_as_agent")
READ_ONLY_MESSAGE = "View as is read-only, so nothing was saved."


class ReadOnlyError(RuntimeError):
    pass


def active() -> dict | None:
    try:
        return st.session_state.get(KEY)
    except Exception:
        return None


def real_reviewer() -> str | None:
    v = active()
    return (v or {}).get("real", {}).get("reviewer_name") if v else st.session_state.get("reviewer_name")


def can_use() -> bool:
    return real_reviewer() == OWNER


def _clear_side_keys() -> None:
    ss = st.session_state
    for k in SIDE_KEYS:
        ss.pop(k, None)
    for k in [k for k in ss.keys() if isinstance(k, str) and k.startswith("_act_last::")]:
        ss.pop(k, None)


def start(role: str, person) -> None:
    """role: "agent" ({"id", "name"}), "team_lead" ({"id", "name"}) or
    "reviewer" (a reviewer's name)."""
    if not can_use() or active():
        return
    ss = st.session_state
    real = {k: ss.get(k) for k in IDENTITY_KEYS}
    for k in IDENTITY_KEYS:
        ss.pop(k, None)
    _clear_side_keys()
    if role == "agent":
        ss["agent_signed_in"] = {"id": person["id"], "name": person["name"]}
        label = person["name"]
    elif role == "team_lead":
        ss["team_lead_signed_in"] = {"id": person["id"], "name": person["name"]}
        label = person["name"]
    else:
        ss["reviewer_name"] = person
        label = person
    ss[KEY] = {"role": role, "name": label, "real": real}
    ss[JUMP] = True


def stop() -> None:
    v = active()
    if not v:
        return
    ss = st.session_state
    for k in IDENTITY_KEYS:
        ss.pop(k, None)
        if v["real"].get(k) is not None:
            ss[k] = v["real"][k]
    ss.pop(KEY, None)
    _clear_side_keys()
    ss[JUMP] = True


ROLE_LABEL = {"agent": "Agent", "team_lead": "Team lead", "reviewer": "Reviewer"}


def banner() -> None:
    """Shown on every page while viewing as someone. Call from app.py before the page runs."""
    v = active()
    if not v:
        return
    with st.sidebar:
        st.warning(f"Viewing as **{v['name']}** ({ROLE_LABEL.get(v['role'], v['role'])}). Read-only.",
                   icon=":material/visibility:")
        if st.button("Back to Weng", key="hub_view_as_stop", type="primary", use_container_width=True):
            stop()
            st.rerun()
    st.info(f"You're viewing the hub as **{v['name']}**. Nothing you do here is saved. "
            "Use **Back to Weng** in the sidebar to return.", icon=":material/visibility:")


# ---------------------------------------------------------------------------
# Read-only database client
# ---------------------------------------------------------------------------
class _ReadOnlyTable:
    def __init__(self, builder):
        self._b = builder

    def _blocked(self, *a, **k):
        raise ReadOnlyError(READ_ONLY_MESSAGE)

    insert = upsert = update = delete = _blocked

    def __getattr__(self, name):
        return getattr(self._b, name)


class ReadOnlyClient:
    def __init__(self, client):
        self._c = client

    def table(self, name):
        return _ReadOnlyTable(self._c.table(name))

    from_ = table

    def rpc(self, *a, **k):
        raise ReadOnlyError(READ_ONLY_MESSAGE)

    def __getattr__(self, name):
        return getattr(self._c, name)
