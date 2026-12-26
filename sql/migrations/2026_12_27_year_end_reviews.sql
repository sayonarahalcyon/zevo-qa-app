-- ZEVO Performance Hub: year-end performance reviews. Run once in the QA app's
-- Supabase project, after 2026_12_26_scorecard.sql. Safe to run twice.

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

select count(*) as reviews from scorecard_reviews;
