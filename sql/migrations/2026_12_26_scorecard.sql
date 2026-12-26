-- ZEVO Performance Hub: Scorecard tables. Run once in the QA app's Supabase project.
-- Safe to run twice: tables are created only if missing and the roster is only
-- seeded while it's empty.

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

-- Starting roster, copied from the standalone scorecard app (Dec 2026).
insert into scorecard_roster (name, team, team_lead, qa_agent_id, qa_aliases)
select v.name, 'Garron''s Angels', v.team_lead, a.id, v.aliases
from (values
  ('Aga Luague', 'Henna Portugal', '9200597', null),
  ('Anthonette Khaye Denosta', 'Stella Albacite', '10544692', null),
  ('Cham', 'Elizabeth Alerta', '10376710', null),
  ('Channie T', 'Henna Portugal', '10876872', null),
  ('Chelle', 'Stella Albacite', '10877331', 'Michell Sabote'),
  ('Elizabeth Alerta', 'Kristine Lariosa', '9571256', null),
  ('Ella Mae Calinawan', 'Elizabeth Alerta', '10877262', null),
  ('Erwin', 'Kristine Lariosa', '9817286', null),
  ('Faith Aragon', 'Henna Portugal', '11246320', null),
  ('Henna Portugal', 'Kristine Lariosa', '10544722', null),
  ('Jewel Christine Cuizon', 'Elizabeth Alerta', '11246312', null),
  ('John Batomalaque', 'Henna Portugal', '10329254', null),
  ('Jojo Mompar', 'Henna Portugal', '10330270', null),
  ('Jose Mikhail Yap', 'Kristine Lariosa', '10877298', null),
  ('July Delima', 'Stella Albacite', '10877348', null),
  ('Mark', 'Stella Albacite', '9817435', null),
  ('Marylyn Yari Aquino', 'Kristine Lariosa', '10877398', null),
  ('Mitch', 'Elizabeth Alerta', '11246311', 'Michelle Enriquez'),
  ('Niño Villafuerte', 'Stella Albacite', '10373232', null),
  ('Noreen Albacite', 'Henna Portugal', '10230256', null),
  ('Petter', 'Elizabeth Alerta', '10877011', 'Kriz Petter Ursal'),
  ('Rencewil Alemania', 'Kristine Lariosa', '10230262', null),
  ('Stella Marie Albacite', 'Kristine Lariosa', '9446880', null),
  ('Weng', 'Kristine Lariosa', null, null)
) as v(name, team_lead, qa_id, aliases)
left join agents a on a.id = v.qa_id
where not exists (select 1 from scorecard_roster);

select count(*) as roster_rows, count(qa_agent_id) as linked_to_qa from scorecard_roster;
