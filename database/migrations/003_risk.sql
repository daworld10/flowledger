create schema if not exists risk;

-- Per-consumer dedupe bookkeeping (separate from the payment-state consumer's).
create table risk.processed_events (
  consumer_name text not null,
  event_id uuid not null,
  kafka_partition int not null,
  kafka_offset bigint not null,
  processed_at timestamptz not null default now(),
  primary key (consumer_name, event_id)
);

-- One row per (event, rule, rule version): the evidence that the rule ran, and why.
create table risk.evaluations (
  id bigserial primary key,
  event_id uuid not null,
  payment_id uuid not null,
  rule_id text not null,
  rule_version int not null,
  outcome text not null check (outcome in ('FLAG', 'PASS')),
  reason text not null,
  evaluated_at timestamptz not null default now(),
  unique (event_id, rule_id, rule_version)
);
create index evaluations_flags_idx on risk.evaluations (evaluated_at desc) where outcome = 'FLAG';
create index evaluations_payment_idx on risk.evaluations (payment_id);

create table risk.dead_letters (
  id bigserial primary key,
  consumer_name text not null,
  kafka_partition int not null,
  kafka_offset bigint not null,
  raw_value bytea,
  error text not null,
  received_at timestamptz not null default now(),
  unique (consumer_name, kafka_partition, kafka_offset)
);

insert into app.schema_migrations (version) values ('003_risk') on conflict do nothing;
