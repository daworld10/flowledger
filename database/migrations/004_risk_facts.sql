-- The risk consumer keeps its own copy of the few facts its rules need,
-- so it does not depend on projection tables built by another consumer.
create table risk.payment_facts (
  event_id uuid primary key,
  payment_id uuid not null,
  merchant_id uuid not null,
  amount_cents bigint not null check (amount_cents > 0),
  event_created_at timestamptz not null
);
create index payment_facts_merchant_time_idx on risk.payment_facts (merchant_id, event_created_at);
insert into app.schema_migrations (version) values ('004_risk_facts') on conflict do nothing;
