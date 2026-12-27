"""Slack House Rules: who acknowledged which announcement, and the Slack rating.

The collector (supabase/functions/slack-house-rules) fills the slack_* tables
(sql/migrations/2026_12_27b_slack_house_rules.sql). This module reads them and
works out the results; the page is pages/hr_rules.py.

Rules: any emoji counts, within 72 hours of the post. The first reaction counts
even if it's removed later. Rating = on time / (on time + late + missed). Posts
that are exempt, or that can't be verified, are left out. A post belongs to the
month (Central time) it was posted in.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import streamlit as st

from lib import db

TZ = ZoneInfo("America/Chicago")
ON_TIME, LATE, MISSED, PENDING, UNVERIFIED, EXEMPT = (
    "on_time", "late", "missed", "pending", "unverified", "exempt")
LABEL = {ON_TIME: "On time", LATE: "Late", MISSED: "Missed", PENDING: "Still open",
         UNVERIFIED: "Can't verify", EXEMPT: "Exempt"}


def parse(ts) -> datetime | None:
    if not ts:
        return None
    if isinstance(ts, datetime):
        return ts
    d = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def month_of(ts) -> str:
    return parse(ts).astimezone(TZ).strftime("%Y-%m")


def month_bounds(month: str) -> tuple[str, str]:
    y, m = map(int, month.split("-"))
    start = datetime(y, m, 1, tzinfo=TZ)
    end = datetime(y + (m == 12), m % 12 + 1, 1, tzinfo=TZ)
    return start.astimezone(timezone.utc).isoformat(), end.astimezone(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Rules (no database, no Streamlit)
# ---------------------------------------------------------------------------
def result_for(post: dict, reaction: dict | None, override: dict | None, linked_at=None, now=None) -> str:
    """One person's result on one post."""
    if override:
        return override["result"]
    now = now or datetime.now(timezone.utc)
    deadline = parse(post["deadline"])
    if reaction:
        exact, seen = parse(reaction.get("reacted_at")), parse(reaction.get("first_seen_at"))
        if (exact and exact <= deadline) or (seen and seen <= deadline):
            return ON_TIME
        return LATE if exact else UNVERIFIED
    if now <= deadline:
        return PENDING
    # "Missed" needs a successful check after the deadline that could see this person.
    checked, linked = parse(post.get("checked_at")), parse(linked_at)
    if checked and checked >= deadline and (not linked or checked >= linked):
        return MISSED
    return UNVERIFIED


def rows_for(posts, required, reactions, overrides, identities, now=None) -> list[dict]:
    """One row per (counted post, linked roster member who had to react)."""
    by_user = {i["user_id"]: i for i in identities}
    post_by = {(p["channel_id"], p["ts"]): p for p in posts if p.get("status") == "counted"}
    react = {(r["channel_id"], r["ts"], r["user_id"]): r for r in reactions}
    over = {(o["channel_id"], o["ts"], o["user_id"]): o for o in overrides}
    out = []
    for q in required:
        post = post_by.get((q["channel_id"], q["ts"]))
        who = by_user.get(q["user_id"])
        if not post or not who or post.get("author_id") == q["user_id"]:
            continue
        k = (q["channel_id"], q["ts"], q["user_id"])
        r = react.get(k)
        out.append({"roster_id": who["roster_id"], "user_id": q["user_id"], "post": post, "reaction": r,
                    "override": over.get(k),
                    "result": result_for(post, r, over.get(k), who.get("linked_at"), now)})
    return out


def tally(rows) -> dict:
    t = {k: 0 for k in LABEL}
    for r in rows:
        t[r["result"]] += 1
    return t


def rating(t: dict) -> float | None:
    """Percent on time, or None when nothing can be counted."""
    n = t[ON_TIME] + t[LATE] + t[MISSED]
    return 100.0 * t[ON_TIME] / n if n else None


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------
def _all(query_fn, size: int = 1000) -> list[dict]:
    """Supabase returns at most 1000 rows a call, so read in pages."""
    out, start = [], 0
    while True:
        chunk = query_fn().range(start, start + size - 1).execute().data or []
        out.extend(chunk)
        if len(chunk) < size:
            return out
        start += size


@st.cache_data(ttl=60, show_spinner=False)
def is_set_up() -> bool:
    c = db.get_client()
    if not c:
        return False
    try:
        c.table("slack_channels").select("id").limit(1).execute()
        return True
    except Exception:
        return False


@st.cache_data(ttl=60, show_spinner=False)
def table(name: str, order: str) -> list[dict]:
    c = db.get_client()
    if not c:
        return []
    return _all(lambda: c.table(name).select("*").order(order))


@st.cache_data(ttl=60, show_spinner=False)
def month_data(month: str) -> dict:
    c = db.get_client()
    empty = {"posts": [], "required": [], "reactions": [], "overrides": []}
    if not c:
        return empty
    lo, hi = month_bounds(month)
    posts = _all(lambda: c.table("slack_announcements").select("*").gte("posted_at", lo).lt("posted_at", hi)
                 .order("posted_at").order("channel_id"))
    ids = [p["ts"] for p in posts]
    out = dict(empty, posts=posts)
    for key in ("required", "reactions", "overrides"):
        for i in range(0, len(ids), 100):
            chunk = ids[i:i + 100]
            out[key] += _all(lambda: c.table(f"slack_{key}").select("*").in_("ts", chunk)
                             .order("channel_id").order("ts").order("user_id"))
    return out


def clear_cache() -> None:
    is_set_up.clear()
    table.clear()
    month_data.clear()


def month_rows(month: str) -> list[dict]:
    d = month_data(month)
    return rows_for(d["posts"], d["required"], d["reactions"], d["overrides"], table("slack_identities", "roster_id"))


def score_from(settings: dict) -> str:
    return str(settings.get("slack_score_from") or "2027-01-01")


def auto_slack(roster_id: str, month: str, settings: dict):
    """(rating, tally) for the scorecard. The rating is None when the month is
    before the start date, still has posts open, or has nothing to count."""
    if month < score_from(settings)[:7] or not is_set_up():
        return None, None
    try:
        start = score_from(settings)
        rows = [r for r in month_rows(month) if r["roster_id"] == roster_id
                and parse(r["post"]["posted_at"]).astimezone(TZ).date().isoformat() >= start]
    except Exception:
        return None, None
    t = tally(rows)
    return (None if t[PENDING] else rating(t)), t


# ---------------------------------------------------------------------------
# Changes (managers only; the page checks)
# ---------------------------------------------------------------------------
def _write(fn) -> str | None:
    c = db.get_client()
    if not c:
        return "Database is not connected. Check the Supabase URL and key in Secrets."
    try:
        fn(c)
        clear_cache()
        return None
    except Exception as e:  # noqa: BLE001
        return str(e)


def set_post_status(post: dict, status: str, by: str) -> str | None:
    return _write(lambda c: c.table("slack_announcements").update({"status": status, "status_by": by})
                  .eq("channel_id", post["channel_id"]).eq("ts", post["ts"]).execute())


def save_overrides(rows: list[dict]) -> str | None:
    return _write(lambda c: c.table("slack_overrides").upsert(rows, on_conflict="channel_id,ts,user_id").execute())


def remove_override(channel_id: str, ts: str, user_id: str) -> str | None:
    return _write(lambda c: c.table("slack_overrides").delete().eq("channel_id", channel_id).eq("ts", ts)
                  .eq("user_id", user_id).execute())


def link_account(roster_id: str, user_id: str | None) -> str | None:
    def go(c):
        c.table("slack_identities").delete().eq("roster_id", roster_id).execute()
        if user_id:
            c.table("slack_identities").insert({"roster_id": roster_id, "user_id": user_id}).execute()
            # Ask the collector to check the last 40 days again for this person.
            since = (datetime.now(timezone.utc) - timedelta(days=40)).isoformat()
            c.table("slack_announcements").update({"checked_at": None}).gte("posted_at", since).execute()
    return _write(go)


def set_author(user_id: str, name: str, on: bool) -> str | None:
    def go(c):
        if on:
            c.table("slack_authors").upsert({"user_id": user_id, "name": name}).execute()
        else:
            c.table("slack_authors").delete().eq("user_id", user_id).execute()
    return _write(go)
