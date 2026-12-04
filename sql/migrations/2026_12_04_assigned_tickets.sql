-- A ticket pushed directly from one reviewer to another for evaluation,
-- bypassing the normal weekly pull/quota -- e.g. "Manually log a ticket" on
-- Weekly QA Batch, submitted straight to Erwin with the escalated flag
-- already set. See lib/db.py (assigned_tickets functions) and
-- pages/1_Weekly_QA_Batch.py ("Submit to Erwin" / "Assigned to you").

create table if not exists assigned_tickets (
    ticket_id text primary key,
    ticket_url text,
    agent_name text,
    assigned_by text not null,
    assigned_to text not null,
    assigned_at timestamptz not null default now()
);

create index if not exists assigned_tickets_assigned_to_idx on assigned_tickets (assigned_to);
