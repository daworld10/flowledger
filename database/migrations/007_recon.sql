create schema if not exists recon;

-- One row per distinct file content (sha256): reprocessing the same content stores nothing twice.
create table recon.settlement_files (
  id uuid primary key default gen_random_uuid(),
  s3_key text not null,
  content_sha256 text not null unique,
  merchant_id uuid not null,
  settlement_date date not null,
  line_count int not null,
  first_seen_at timestamptz not null default now()
);

-- Original lines kept verbatim (raw_line), including unparseable ones.
create table recon.settlement_lines (
  id bigserial primary key,
  file_id uuid not null references recon.settlement_files(id),
  line_number int not null,
  line_id text,
  payment_id uuid,
  refund_id uuid,
  line_type text,
  amount_cents bigint,
  currency text,
  raw_line text not null,
  parse_error text,
  unique (file_id, line_number)
);

-- Every processing attempt, including re-runs of the same file.
create table recon.runs (
  id uuid primary key default gen_random_uuid(),
  file_id uuid not null references recon.settlement_files(id),
  started_at timestamptz not null default now(),
  finished_at timestamptz,
  status text not null check (status in ('RUNNING', 'COMPLETED', 'FAILED')),
  matched int, missing int, duplicates int, amount_mismatches int, unexpected int, invalid int,
  new_exceptions int,
  error text
);

-- An expected movement matched to a settlement line (once only).
create table recon.matches (
  movement_id uuid primary key,
  line_id bigint not null unique references recon.settlement_lines(id),
  file_id uuid not null references recon.settlement_files(id),
  run_id uuid not null references recon.runs(id),
  matched_at timestamptz not null default now()
);

-- Discrepancies: immutable. exception_key makes detection idempotent.
create table recon.exceptions (
  id uuid primary key default gen_random_uuid(),
  exception_key text not null unique,
  exception_type text not null check (exception_type in
    ('MISSING_SETTLEMENT', 'DUPLICATE_LINE', 'AMOUNT_MISMATCH', 'UNEXPECTED_LINE', 'INVALID_LINE')),
  file_id uuid not null references recon.settlement_files(id),
  movement_id uuid,
  line_id bigint references recon.settlement_lines(id),
  expected_cents bigint,
  actual_cents bigint,
  detail text not null,
  detected_run_id uuid not null references recon.runs(id),
  detected_at timestamptz not null default now()
);

-- Append-only audit history. Status is derived from the latest event.
create table recon.exception_events (
  id bigserial primary key,
  exception_id uuid not null references recon.exceptions(id),
  event_type text not null check (event_type in ('DETECTED', 'RESOLVED', 'REOPENED')),
  actor text not null,
  note text,
  created_at timestamptz not null default now()
);
create index exception_events_exc_idx on recon.exception_events (exception_id, id desc);

create function recon.forbid_change() returns trigger language plpgsql as $$
begin
  raise exception 'recon.% is append-only', tg_table_name;
end $$;
create trigger settlement_files_immutable before update or delete on recon.settlement_files
  for each row execute function recon.forbid_change();
create trigger settlement_lines_immutable before update or delete on recon.settlement_lines
  for each row execute function recon.forbid_change();
create trigger matches_immutable before update or delete on recon.matches
  for each row execute function recon.forbid_change();
create trigger exceptions_immutable before update or delete on recon.exceptions
  for each row execute function recon.forbid_change();
create trigger exception_events_immutable before update or delete on recon.exception_events
  for each row execute function recon.forbid_change();

create view recon.exception_status as
select e.*, ev.event_type as last_event,
       case when ev.event_type = 'RESOLVED' then 'RESOLVED' else 'OPEN' end as status,
       ev.actor as last_actor, ev.note as last_note, ev.created_at as last_event_at
from recon.exceptions e
join lateral (select * from recon.exception_events x where x.exception_id = e.id
              order by x.id desc limit 1) ev on true;

insert into app.schema_migrations (version) values ('007_recon') on conflict do nothing;
