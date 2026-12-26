-- Ticket QA Sampler — Supabase (Postgres) schema
-- Run this once in the Supabase SQL editor for a new project.
-- Replaces the Claude artifact's `db` capability (a small document store);
-- table names match the original collections 1:1.

-- Team leads, each with their own Team Lead Dashboard (a rollup of, and
-- drill-down into, the agents assigned to them). Seeded below with the 3
-- real team leads so new installs have them from day one, but not fixed at
-- 3 — a reviewer can add or remove one from QA Log → Manage team leads.
-- team_lead_id on agents (further down) is the actual agent→team-lead
-- assignment.
create table if not exists team_leads (
    id             text primary key,          -- slug, e.g. "aga-luague"
    name           text not null,
    password_hash  text,                      -- bcrypt hash for Team Lead Dashboard sign-in;
                                                -- NULL until a reviewer sets one (see
                                                -- QA Log → Manage team leads)
    updated_at     timestamptz not null default now()
);

insert into team_leads (id, name) values
    ('aga-luague', 'Aga Luague'),
    ('elizabeth-alerta', 'Elizabeth Alerta'),
    ('stella-albacite', 'Stella Albacite')
on conflict (id) do nothing;

create table if not exists agents (
    id             text primary key,          -- Intercom admin id
    name           text not null,
    email          text,
    password_hash  text,                      -- bcrypt hash for My Dashboard sign-in;
                                                -- NULL until a reviewer sets one (see
                                                -- QA Log → Manage agents)
    team_lead_id   text references team_leads(id) on delete set null,  -- which team
                                                       -- lead this agent rolls up under, if
                                                       -- any (see QA Log → Manage agents →
                                                       -- Assign a team lead); set null rather
                                                       -- than blocked if that team lead is
                                                       -- later removed
    updated_at     timestamptz not null default now()
);

create table if not exists reviewed (
    id           text primary key,         -- Intercom conversation id
    subject      text,
    state        text,
    url          text,
    reviewed_at  timestamptz not null default now()
);

create table if not exists weekly_picks (
    id          text primary key,          -- "<agent_id>__<week_start ISO date>"
    agent_id    text not null,
    agent_name  text not null,
    week_start  date not null,
    tickets     jsonb not null default '[]'::jsonb,  -- [{id, topic, reason, subject, url, reviewed}]
    updated_at  timestamptz not null default now()
);

create table if not exists qa_entries (
    id                     text primary key,   -- Intercom conversation id
    agent_id               text,
    agent_name             text not null,
    ticket_id              text not null,
    ticket_link            text,
    zomp_link              text,
    renter_host            text,
    concern_types          jsonb not null default '[]'::jsonb,
    scores                 jsonb not null default '{}'::jsonb,
    remarks                jsonb not null default '{}'::jsonb,
    overall_comments       text,
    total_score            int not null default 0,
    result                 text not null,          -- PASS | COACHING | FAIL | AUTO FAIL
    critical_errors        jsonb not null default '{}'::jsonb,
    critical_error_status  text,
    qa_reviewer            text not null,
    qa_date                date not null,
    is_test                boolean not null default false,  -- flagged via the "Mark as test audit" checkbox;
                                                              -- excluded from the QA Log's dashboard totals and
                                                              -- per-agent rollup, but still visible in the audit log
    is_escalated           boolean not null default false,  -- flagged via "Mark as escalated" or auto-set when the
                                                              -- ticket came from "Manually log a ticket" (as opposed
                                                              -- to the random Weekly QA batch / Quick Sample pulls)
    channel                text not null default 'Chat',     -- "Chat" (every audit so far, sourced from an
                                                              -- Intercom conversation) or "Phone" (Phone Support
                                                              -- Ticket evaluations, added later) — see QA Log's
                                                              -- Audit log filter
    recording_link         text,                              -- phone audits only: link to the call recording
                                                              -- the audit was scored from
    ticket_submitted_by    text,                              -- phone audits only: "Sales" or "T1", the team that
                                                              -- submitted the phone ticket for evaluation
    created_at             timestamptz not null default now(),
    updated_at             timestamptz not null default now()
);

-- One-time, read-only import from the retired "2026 - ZEVO QA Tracker v2"
-- Google Sheet (see the Historical Log page). Nothing in the app writes to
-- this table after the import — it's a reference archive, deliberately
-- separate from qa_entries so old sheet rows never mix into the live QA
-- Log's dashboard, pass rate, or per-agent rollup.
create table if not exists historical_qa_entries (
    id                     text primary key,   -- "sheet_<tab>_<sheet row>"
    source_tab             text not null,      -- which tab of the old sheet this came from
    submitted_at           timestamptz,        -- form-submission timestamp, when parseable
    qa_date                date,               -- date of the audit, when parseable
    agent_name             text not null,
    ticket_link            text,
    zomp_link              text,
    renter_host            text,
    concern_types          jsonb not null default '[]'::jsonb,
    scores                 jsonb not null default '{}'::jsonb,   -- {acknowledge, communication, policy, resolution, documentation}
    remarks                jsonb not null default '{}'::jsonb,   -- same keys, per-category remarks
    overall_comments       text,
    total_score            int,
    result                 text,               -- PASS | COACHING | FAIL | AUTO FAIL
    qa_reviewer            text,
    critical_errors        jsonb not null default '{}'::jsonb,   -- {refund, access, policy, safety}
    critical_error_status  text,
    imported_at            timestamptz not null default now()
);

-- Agent-submitted questions/disputes from My Dashboard's inline "Question or
-- dispute about this audit?" form — replaces the old external QA Audit
-- Question & Dispute Form (Google Form). Always tied to one qa_entries row
-- via entry_id, since the app already knows who the agent is and which
-- audit they're looking at.
create table if not exists disputes (
    id                   text primary key,
    entry_id             text not null references qa_entries(id) on delete cascade,
    agent_id             text,
    agent_name           text not null,
    request_type         text not null check (request_type in ('question', 'dispute')),
    categories           jsonb not null default '[]'::jsonb,
    message              text not null,
    supporting_evidence  text,
    status               text not null default 'open' check (status in ('open', 'resolved')),
    reviewer_response    text,
    resolved_by          text,
    resolved_at          timestamptz,
    is_test              boolean not null default false,  -- test rows (created directly, not
                                                              -- via the agent form) excluded from
                                                              -- the Questions & Disputes open/resolved counts
    submitted_by         text,                             -- who actually filed this, when it
                                                              -- isn't the agent themselves (e.g. a
                                                              -- team lead submitting on the agent's
                                                              -- behalf from the Team Lead Dashboard's
                                                              -- drill-down) -- NULL means the agent
                                                              -- submitted it themselves
    created_at           timestamptz not null default now(),
    updated_at           timestamptz not null default now()
);

-- Phone audit queue and phone-only evaluators (see
-- sql/migrations/2026_11_07_phone_queue_and_evaluators.sql).
create table if not exists evaluators (
    id             text primary key,          -- slug, e.g. "alrose-santos"
    name           text not null,
    password_hash  text,                      -- NULL until Weng sets one
    created_at     timestamptz not null default now(),
    updated_at     timestamptz not null default now()
);

create table if not exists phone_queue (
    ticket_id      text primary key,          -- Intercom conversation id
    ticket_url     text,
    agent_name     text,                      -- assignee when loaded, for the list
    call_ids       jsonb not null default '[]'::jsonb,  -- Intercom call ids found on the ticket
    loaded_by      text,
    loaded_at      timestamptz not null default now(),
    notified_at    timestamptz,               -- set when "Notify channel" announced it
    claimed_by     text,
    claimed_at     timestamptz,
    ticket_submitted_by text                  -- "Sales" or "T1", optional at load; pre-fills the audit form
);

create index if not exists idx_phone_queue_claimed_by on phone_queue (claimed_by);
create index if not exists idx_phone_queue_notified on phone_queue (notified_at);

-- Calibration mode (see sql/migrations/2026_11_07b_calibration.sql).
-- Calibration scores never go into qa_entries or any dashboard.
create table if not exists calibration_sessions (
    id             text primary key,          -- uuid4
    ticket_id      text not null,             -- Intercom conversation id
    ticket_url     text,
    agent_name     text,                      -- assignee when the session was started
    participants   jsonb not null default '[]'::jsonb,  -- evaluator names who score it
    created_by     text,
    created_at     timestamptz not null default now(),
    closed_at      timestamptz                -- set when Weng closes the session
);

create table if not exists calibration_scores (
    session_id       text not null references calibration_sessions (id) on delete cascade,
    evaluator        text not null,
    scores           jsonb not null default '{}'::jsonb,
    remarks          jsonb not null default '{}'::jsonb,
    critical_errors  jsonb not null default '{}'::jsonb,
    overall_comments text,
    zomp_link        text,                                 -- the ZOMP link this participant checked
    total_score      integer,
    result           text,
    submitted_at     timestamptz not null default now(),
    primary key (session_id, evaluator)
);

create index if not exists idx_calibration_sessions_ticket on calibration_sessions (ticket_id);

create index if not exists idx_agents_team_lead on agents (team_lead_id);
create index if not exists idx_qa_entries_agent on qa_entries (agent_name);
create index if not exists idx_qa_entries_qa_date on qa_entries (qa_date);
create index if not exists idx_weekly_picks_agent on weekly_picks (agent_id);
create index if not exists idx_historical_qa_entries_agent on historical_qa_entries (agent_name);
create index if not exists idx_historical_qa_entries_date on historical_qa_entries (qa_date);
create index if not exists idx_disputes_entry on disputes (entry_id);
create index if not exists idx_disputes_agent on disputes (agent_id);
create index if not exists idx_disputes_status on disputes (status);

-- Row Level Security: the app connects with the Supabase anon/service key
-- set in Streamlit secrets, and enforces who can *write* itself (the
-- reviewer password gate in lib/auth.py). If you'd rather enforce reads/
-- writes at the database level too, enable RLS and add policies here —
-- left permissive by default so the app works out of the box.

-- Autosaved audit drafts and "stay signed in" sessions
-- (sql/migrations/2026_11_12_drafts_and_sessions.sql).
create table if not exists audit_drafts (
    ticket_id   text not null,
    author      text not null,
    data        jsonb not null default '{}'::jsonb,
    updated_at  timestamptz not null default now(),
    primary key (ticket_id, author)
);

create table if not exists app_sessions (
    token_hash  text primary key,
    kind        text not null,          -- 'reviewer' or 'evaluator'
    ident       text not null,          -- reviewer name, or evaluators.id
    name        text not null,
    created_at  timestamptz not null default now(),
    expires_at  timestamptz not null
);


-- Scorecard (ZEVO Performance Hub), sql/migrations/2026_12_26_scorecard.sql.

create table if not exists scorecard_roster (
    id           uuid primary key default gen_random_uuid(),
    name         text not null,
    team         text,
    team_lead    text,
    active       boolean not null default true,
    qa_agent_id  text references agents(id) on delete set null,  -- their QA account, if any
    qa_aliases   text,                                           -- older names in QA audits, comma-separated
    created_at   timestamptz not null default now()
);

create table if not exists scorecard_scores (
    roster_id   uuid not null references scorecard_roster(id) on delete cascade,
    month       text not null check (month ~ '^\d{4}-(0[1-9]|1[0-2])$'),
    qa          numeric(5,2) check (qa between 0 and 100),       -- manager override; empty = QA section average
    csat        numeric(5,2) check (csat between 0 and 100),
    tht         numeric(5,2) check (tht between 0 and 100),
    sched       numeric(5,2) check (sched between 0 and 100),
    slack       numeric(5,2) check (slack between 0 and 100),
    weights     jsonb,
    notes       text,
    updated_by  text,
    updated_at  timestamptz not null default now(),
    primary key (roster_id, month)
);

create table if not exists scorecard_settings (
    key         text primary key,
    value       jsonb,
    updated_at  timestamptz not null default now()
);

-- Only the app's server-side key reaches these tables.
alter table scorecard_roster enable row level security;
alter table scorecard_scores enable row level security;
alter table scorecard_settings enable row level security;
grant select, insert, update, delete on scorecard_roster, scorecard_scores, scorecard_settings to service_role;

insert into scorecard_settings (key, value) values
  ('entry_reviewers', '[]'::jsonb),
  ('entry_team_leads', 'false'::jsonb)
on conflict (key) do nothing;


-- Year-end reviews (sql/migrations/2026_12_27_year_end_reviews.sql)

create table if not exists scorecard_reviews (
    id                    uuid primary key default gen_random_uuid(),
    roster_id             uuid not null references scorecard_roster(id) on delete cascade,
    year                  int  not null check (year between 2020 and 2100),
    status                text not null default 'draft'
                          check (status in ('draft', 'shared', 'employee_signed', 'completed')),
    details               jsonb not null default '{}'::jsonb,  -- job title, department, reviewer, period, date, HR
    content               jsonb not null default '{}'::jsonb,  -- goals, quarters, competencies, overall, plan
    employee_input        jsonb not null default '{}'::jsonb,  -- employee's goal comments and overall comments
    employee_signed_name  text,
    employee_signed_at    timestamptz,
    reviewer_signed_name  text,
    reviewer_signed_at    timestamptz,
    updated_by            text,
    created_at            timestamptz not null default now(),
    updated_at            timestamptz not null default now(),
    unique (roster_id, year)
);

alter table scorecard_reviews enable row level security;
grant select, insert, update, delete on scorecard_reviews to service_role;

insert into scorecard_settings (key, value) values ('reviews_team_leads', 'false'::jsonb)
on conflict (key) do nothing;

