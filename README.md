# ZEVO Performance Hub

One app for agent performance. **Scorecard** is home: each agent's monthly Zevo Customer Support Scorecard (QA 60%, CSAT 25%, Ticket Handling Time 5%, Schedule Adherence 5%, Slack House Rules Adherence 5%; passing 80%) with a quarterly rollup. **QA** is a section inside it: everything the Ticket QA Sampler below does, unchanged. **Slack House Rules** records who acknowledged each announcement (see below). **CSAT and Schedule Adherence** are listed as coming soon; each will get its own section and fill its scorecard rating automatically, the way QA does now.

## Hub: who sees what

Everyone signs in on one page (Sign in) with the same passwords as before.

| Signed in as | Sees |
|---|---|
| Agent | My scorecard, My QA dashboard |
| Team lead | Team overview and Agent scorecards for their team, Team Lead Dashboard |
| Reviewer (Erwin, Weng, Kristine) | Every Scorecard and QA page |
| Weng, Kristine | Also Roster and Settings |
| Phone evaluator | Phone Queue and Calibration only (unchanged) |

Enter ratings (CSAT, THT, Schedule, Slack, and an optional QA override) is open to Weng and Kristine; Settings can switch it on for Erwin or for team leads (their own team only). The old My_Dashboard and Team_Lead_Dashboard links open Sign in with the right role picked.

**QA rating:** the average total score of the agent's non-test QA audits that month, the same Avg Score My Dashboard shows for a monthly period. A manager can override it for a month.

**Setup for the hub:** run `sql/migrations/2026_12_26_scorecard.sql` in Supabase (it creates `scorecard_roster`, `scorecard_scores` and `scorecard_settings`, and seeds the roster). The hub needs the Supabase **service_role** key in `[supabase] key`, because these tables, like `agents` and `qa_entries`, have row level security on.

## Slack House Rules

Any emoji reaction within 72 hours of a post counts, even if it's removed later. Rating = on time ÷ (on time + late + missed); exempt and unverifiable posts are left out; a post belongs to the month (Central time) it was posted in. Scoring starts `2027-01-01` (`slack_score_from` in `scorecard_settings`).

Setup, in this order:

1. Run `sql/migrations/2026_12_27b_slack_house_rules.sql` in Supabase. It adds `slack_*` tables only. Then add the channels and priority authors (see the note in that file).
2. In Supabase, Edge Functions: create `slack-house-rules` from `supabase/functions/slack-house-rules/index.ts`, with **Verify JWT off**.
3. Create the Slack app from `slack/house-rules-manifest.json` and install it to the workspace.
4. Add the function secrets `SLACK_BOT_TOKEN`, `SLACK_SIGNING_SECRET` and `SWEEP_SECRET` (a long random string). Never commit them.
5. Invite the app to each tracked channel (`/invite @ZEVO House Rules`). Don't invite it to channels shared with another organization.
6. Schedule the hourly catch-up (Database, Cron): a POST to the function with header `x-sweep-secret`. Send `{"days": 30}` once to load recent posts for reference.
7. In the hub, Slack House Rules: link any unmatched Slack accounts, add Hebron under Setup, check results against Slack, then switch on scorecard filling.

Scorecard code: `lib/scorecard.py` and `pages/sc_*.py`. Router: `app.py`.

---

# Ticket QA Sampler

ZEVO Support's Intercom ticket QA tool — samples closed Intercom conversations for review, scores them against a 100-point rubric (5 categories for chat, 6 for phone), and tracks results. Replaces the "2026 - ZEVO QA Tracker v2" Google Sheet, which is being sunset — log new QA audits here, not in the sheet.

Originally built as an in-conversation Claude artifact; this is the standalone Streamlit rebuild so it can run on its own from GitHub + Streamlit Community Cloud.

## Pages

- **Quick sample** (`app.py`) — pull a random closed conversation in a date range, optionally filtered by agent, and score it.
- **Weekly QA Batch** — pulls 3 topic-diverse tickets per agent per week (AI-assisted topic diversity via Anthropic, falls back to random if not configured).
- **QA Log** — dashboard (totals, pass/coaching/fail, avg score, pass rate), per-agent rollup with weekly quota tracking, a filterable audit log (filter by agent, result, channel, date, or free text), and the scoring guide.
- **Historical Log** — read-only archive of evaluations imported from the retired "2026 - ZEVO QA Tracker v2" Google Sheet. Kept separate from the QA Log's live dashboard/rollup so old sheet data never mixes into current metrics.
- **Questions & Disputes** — reviewer inbox for questions/disputes agents submit inline on My Dashboard. Linked from QA Log (with an open-count badge) and Home.
- **My Dashboard** — each agent's own read-only view of their evaluations: summary metrics, a score trend chart, a per-category rubric breakdown, and the full list of their audits, with an inline form to ask a question or dispute a score. Signs in with their name and a password a reviewer sets for them — see "Agent access" below.
- **Team Lead Dashboard** — each team lead's own view of the agents assigned to them: a team-wide rollup (same shape as QA Log's per-agent rollup, scoped to their team) plus a drill-down into any one of their agents' own My Dashboard view, read-only except for one thing: a team lead can submit a question or dispute on an agent's behalf, right from that drill-down, same form an agent uses on their own My Dashboard. Signs in the same way as My Dashboard — see "Team lead access" below.
- **Phone Queue** — phone tickets loaded for evaluation. A reviewer pastes a batch of Intercom ticket links, then clicks **Notify channel** once to post one message for the batch to the phone QA Slack channel. Erwin or a phone evaluator claims a ticket (locked to them so nobody audits the same call twice), listens to the call and reads its transcript right in the app (fetched from Intercom's Calls API with the app's token, so no Intercom login is needed), and audits it on the phone rubric. The person who claimed a ticket, or Weng, can release it back to the queue. Phone evaluators sign in here and see only this page and Calibration — see "Phone evaluator access" below.
- **Calibration** — Weng starts a session on a phone ticket and picks who scores it (reviewers and/or phone evaluators). Each person scores the call on the phone rubric on their own; scores stay hidden from the other participants until everyone has submitted, then lock and show side by side with the spread per category. Weng can see the comparison any time, and close or delete sessions. Calibration scores are stored separately and never count toward any dashboard, pass rate, agent view or the backup sheet.

## Setup

1. **Supabase**: create a project, then run `sql/schema.sql` in its SQL editor. Copy the project URL and an API key (anon key is fine — the app enforces write access itself via the reviewer password gate, see below).
2. **Intercom**: create a Custom App / access token with read access to conversations and admins.
3. **Anthropic (optional)**: an API key for the Weekly QA Batch's topic-diversity sampling. Without one, batches fall back to plain random selection — everything else still works.
4. **Secrets**: copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml` for local runs (gitignored), or paste the same keys into your Streamlit Community Cloud app's **Settings → Secrets**. You'll need:
   - `[supabase] url`, `key`
   - `[intercom] access_token`
   - `[anthropic] api_key` (optional)
   - `[reviewer_passwords]` — a password for each of Erwin Bagnol, Weng Yee, Kristine Lariosa. Only these three can submit/edit a QA audit or mark a ticket reviewed; anyone with the app link can browse read-only.
5. **Agent access (My Dashboard)**: unlike the three reviewer passwords, agent passwords aren't a secret you set once — they're bcrypt hashes stored per-agent in `agents.password_hash`, since the agent roster is learned automatically and grows without a redeploy. A reviewer sets or resets an agent's password from **QA Log → Manage agents → Set / reset My Dashboard password**; an agent can change it themselves afterward from My Dashboard. Nobody has one until a reviewer sets it.
6. **Team lead access (Team Lead Dashboard)**: same pattern as agent passwords, in a separate `team_leads` table — a reviewer sets or resets a team lead's password from **QA Log → Manage team leads**, and the team lead can change it themselves afterward from their dashboard. Which agents a team lead sees is set separately, per agent, from **QA Log → Manage agents → Assign a team lead**; an agent with no team lead assigned just doesn't show up on anyone's rollup. `sql/schema.sql` seeds the 3 real team leads (Aga Luague, Elizabeth Alerta, Stella Albacite) for a new install, but that's just a starting point — a reviewer can add or remove a team lead at any time from the same **Manage team leads** panel; removing one unassigns (doesn't delete) any agents under them.
6b. **Phone evaluator access (Phone Queue)**: same password pattern again, in an `evaluators` table — Weng adds a phone evaluator and sets or resets their password from **QA Log → Manage phone evaluators**. A phone evaluator sees only the Phone Queue and can audit phone tickets only. **Slack notify (optional)**: add `[slack] phone_qa_webhook_url` (an incoming webhook for the phone QA channel) to Secrets; until it's there the Notify channel button stays disabled. The Intercom token needs read access to calls for the recording and transcript to play.
7. **Google Sheets backup (optional)**: every saved QA audit can also be mirrored, live, into a separate Google Sheet — distinct from the retired sheet imported into Historical Log. Requires a Google Cloud service account: Google Cloud Console → create/select a project → enable the **Google Sheets API** → IAM & Admin → Service Accounts → create one → Keys → Add key → JSON → share the target sheet with that service account's `client_email` as an Editor → add its key fields and the sheet's id under `[gcp_service_account]` / `qa_backup_sheet_id` in Secrets (see `.streamlit/secrets.toml.example`). Skip this section entirely and the app just skips the backup — Supabase stays the source of truth either way.
8. **Existing database?** Run any migration in `sql/migrations/` you haven't applied yet, in date order, in the Supabase SQL editor before deploying this version of the code — new installs don't need them, since `sql/schema.sql` already includes every column. Team Lead Dashboard needs `2026_10_03_add_team_leads.sql`; if you already ran that one before adding or removing a team lead was supported, also run the follow-up `2026_10_03b_team_leads_fk_set_null.sql`. The Channel tag on QA audits needs `2026_10_03c_add_channel.sql`. The call recording link on phone audits needs `2026_10_19_add_recording_link.sql`. Letting a team lead submit a dispute on an agent's behalf needs `2026_10_03d_add_disputes_submitted_by.sql`. The Phone Queue and phone evaluators need `2026_11_07_phone_queue_and_evaluators.sql`. Calibration needs `2026_11_07b_calibration.sql`.
9. **Run locally**: `pip install -r requirements.txt && streamlit run app.py`
10. **Deploy**: push this repo to GitHub, then create a new app on [share.streamlit.io](https://share.streamlit.io) pointed at it (main file: `app.py`). Add the secrets there before first load.

## First-deploy sanity check

`lib/intercom_client.py` was written from Intercom's public API docs, not verified against a live workspace. Before trusting it day-to-day, run one Quick Sample pull and check:

- that **Exclude Fin AI-handled tickets** actually excludes anything — if the `ai_agent_participated` field isn't filterable via the Search API in this workspace, the app falls back to an unfiltered search and shows a warning rather than erroring out; verify the Fin badge on what you get.
- that `custom_attributes["AI Title"]` is the right key for this workspace's Fin-generated conversation title.

## Deliberate differences from the original sheet

- **Resolution Quality** now offers 0/10/20 (the sheet only allowed 0 or 20 — no middle tier).
- **Acknowledge Issue, Communication, Documentation** now include 0 as an option (the sheet's dropdown only allowed 5/10/15).
- Policy Accuracy/Process Compliance/Risk & Safety is unchanged (15/25/35).
- Result thresholds, the AUTO FAIL rule, and the 5-category/100-point structure match the sheet exactly.
- Per-agent and dashboard stats are computed live from real data, not the sheet's broken hardcoded `QA Stats` rows.
- Not rebuilt (considered non-essential/archival): the sheet's monthly archive tabs, its native pivot table, and the `FOR STELLA` change-request log. The `Questions` FAQ log is kept as static reference content in the Scoring Guide. The QA Audit Question & Dispute Form (Google Form) has been superseded by an in-app equivalent — see "Questions & disputes" below.
- **Questions & disputes**: agents submit questions/disputes directly on the audit, from My Dashboard, instead of a separate Google Form — see the `disputes` table in `sql/schema.sql` and `lib/disputes.py`. Reviewers respond from its own **Questions & Disputes** page (linked from QA Log, with an open-count badge, and from Home); an actual score change still goes through the existing "Edit score" → reason "Dispute" flow (`qa_entries.edit_log`), which the panel links straight into. `disputes.is_test` mirrors `qa_entries.is_test` — test rows still show in the panel (tagged 🧪 TEST) but are excluded from the open/resolved counts.
- The agent roster is learned automatically from Intercom conversations as tickets are opened (Kristine/Weng/Erwin excluded as non-frontline), not the sheet's static `Lists` tab.
- The sheet's monthly archive tabs *are* now rebuilt, as a one-time import into `historical_qa_entries` (see the Historical Log page) — 116 real evaluations across the main tab and the August archive tab, skipping test/placeholder rows and one tab that turned out to be a duplicate of another. It's read-only reference data; nothing in the app writes to it, and it's excluded from the QA Log's live dashboard and per-agent rollup so it can't skew current numbers.
- **Channel tag**: every QA audit now carries a "Channel" field — "Chat" (every audit logged so far) or "Phone" — set on the QA Audit form and filterable in the QA Log's Audit log, added ahead of Phone Support Ticket evaluations that aren't logged yet. Existing audits default to "Chat".
- **Phone audits** (added 2026-10-19): choosing Channel = Phone on the QA Audit form switches it to the phone rubric — six categories (Opening & Verification 10, Acknowledge & Listen 10, Communication & Call Control 15, Policy Accuracy / Process Compliance / Risk & Safety 30, Resolution & Closing 20, Documentation 15) and five phone critical errors — plus a Call recording link field. Same 100-point scale and PASS 85 / COACHING 70 / FAIL thresholds as chat, so totals compare directly. The rubric (phone scores are whole numbers from 0 to each category's points, with no fixed levels) and the critical errors live in `lib/constants.py` (`PHONE_RUBRIC`, `PHONE_RUBRIC_GUIDE`, `PHONE_CRITICAL_ERRORS`); change them there. My Dashboard and the Team Lead drill-down show a separate category breakdown for chat and phone audits (totals, trend and pass rate stay combined), the question/dispute form offers the phone categories on a phone audit, and the backup sheet gets Recording Link and Phone category columns at the end. Phone audits are scored from the call recording, and the call's Intercom/ZOMP notes are checked for Documentation.
- **My Dashboard** and **Team Lead Dashboard** have no equivalent in the original sheet — agents and team leads previously had to ask a reviewer to pull up their own or their team's scores. Both are read-only and additive: neither changes how audits are scored or logged. Team Lead Dashboard's rollup and drill-down reuse the exact same numbers and charts as My Dashboard (`lib/agent_dashboard.py`), just scoped to one team lead's assigned agents, so a team lead and their agent are always looking at the same figures.
