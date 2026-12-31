create table if not exists tg_accounts (
  user_id uuid primary key references auth.users on delete cascade,
  session text not null
);
alter table tg_accounts add column if not exists phone text,
  add column if not exists code_hash text,
  add column if not exists ready boolean default true,
  add column if not exists locked_until bigint default 0;
create table if not exists rules (
  id bigint generated always as identity primary key,
  user_id uuid not null references auth.users on delete cascade,
  source text not null, dest text not null, source_name text, dest_name text,
  include text default '', exclude text default '',
  replace_from text default '', replace_to text default '',
  delay int default 0, start_hour int default 0, end_hour int default 0,
  active boolean default true
);
alter table rules add column if not exists last_id bigint;
alter table tg_accounts enable row level security;
alter table rules enable row level security;
