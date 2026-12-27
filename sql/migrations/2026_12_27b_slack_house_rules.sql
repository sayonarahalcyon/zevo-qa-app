-- ZEVO Performance Hub: Slack House Rules tracking. Run once in Supabase, after
-- 2026_12_26_scorecard.sql. Safe to run twice. Only adds tables whose names
-- start with slack_ and two settings; nothing existing is changed.
--
-- To remove it all:
--   drop table if exists slack_overrides, slack_reactions, slack_required,
--     slack_announcements, slack_identities, slack_users, slack_authors, slack_channels;
--   delete from scorecard_settings where key like 'slack\_%';

create table if not exists slack_channels (
    id             text primary key,                 -- Slack channel id
    name           text not null,
    rule           text not null check (rule in ('all', 'leaders', 'tagged')),
    active         boolean not null default true,
    last_synced_at timestamptz,
    last_error     text
);

-- People whose new posts count as announcements in 'leaders' and 'tagged' channels.
create table if not exists slack_authors (
    user_id text primary key,
    name    text not null
);

create table if not exists slack_users (
    user_id text primary key,
    name    text not null
);

-- Which Slack account belongs to which scorecard roster member.
create table if not exists slack_identities (
    roster_id uuid primary key references scorecard_roster(id) on delete cascade,
    user_id   text not null unique,
    linked_at timestamptz not null default now()
);

create table if not exists slack_announcements (
    channel_id  text not null references slack_channels(id),
    ts          text not null,                       -- Slack message id
    author_id   text,
    posted_at   timestamptz not null,
    deadline    timestamptz not null,
    excerpt     text,
    link        text,
    kind        text not null check (kind in ('all', 'leader', 'tagged')),
    status      text not null check (status in ('counted', 'excluded', 'review')),
    status_note text,
    status_by   text,
    checked_at  timestamptz,                         -- last successful reaction check
    created_at  timestamptz not null default now(),
    primary key (channel_id, ts)
);
create index if not exists slack_announcements_posted on slack_announcements (posted_at);

-- Who was in the channel when the post was first collected.
create table if not exists slack_required (
    channel_id text not null,
    ts         text not null,
    user_id    text not null,
    primary key (channel_id, ts, user_id),
    foreign key (channel_id, ts) references slack_announcements (channel_id, ts) on delete cascade
);

-- First reaction per person per post, roster members only. Never deleted when
-- someone removes their emoji.
create table if not exists slack_reactions (
    channel_id    text not null,
    ts            text not null,
    user_id       text not null,
    emoji         text,
    reacted_at    timestamptz,                       -- exact time, from the live event
    first_seen_at timestamptz not null default now(),
    primary key (channel_id, ts, user_id),
    foreign key (channel_id, ts) references slack_announcements (channel_id, ts) on delete cascade
);

create table if not exists slack_overrides (
    channel_id text not null,
    ts         text not null,
    user_id    text not null,
    result     text not null check (result in ('exempt', 'on_time', 'missed')),
    reason     text not null,
    made_by    text,
    made_at    timestamptz not null default now(),
    primary key (channel_id, ts, user_id),
    foreign key (channel_id, ts) references slack_announcements (channel_id, ts) on delete cascade
);

-- Only server-side keys reach these tables.
do $$
declare t text;
begin
  foreach t in array array['slack_channels','slack_authors','slack_users','slack_identities',
                           'slack_announcements','slack_required','slack_reactions','slack_overrides'] loop
    execute format('alter table %I enable row level security', t);
    execute format('grant select, insert, update, delete on %I to service_role', t);
  end loop;
end $$;

-- Channels and priority authors are added separately; they're kept out of this public repo:
--   insert into slack_channels (id, name, rule) values ('<channel id>', '<name>', 'all' | 'leaders' | 'tagged');
--   insert into slack_authors (user_id, name) values ('<member id>', '<name>');

insert into scorecard_settings (key, value) values
  ('slack_score_from', '"2027-01-01"'::jsonb),
  ('slack_auto_fill', 'false'::jsonb)
on conflict (key) do nothing;

select (select count(*) from slack_channels) as channels, (select count(*) from slack_authors) as authors;
