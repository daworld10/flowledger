alter table projection.payment_read_model add column refunded_cents bigint not null default 0;

-- Expected-money ledger: one row per capture/refund event. Append-only.
create table projection.movements (
  movement_id uuid primary key,          -- = the causing event_id, so replays cannot double-count
  payment_id uuid not null,
  merchant_id uuid not null,
  movement_type text not null check (movement_type in ('CAPTURE', 'REFUND')),
  amount_cents bigint not null check (amount_cents > 0),
  currency char(3) not null check (currency = 'USD'),
  occurred_at timestamptz not null,
  refund_id uuid
);
create index movements_payment_idx on projection.movements (payment_id);
create index movements_time_idx on projection.movements (occurred_at);

create function projection.forbid_movement_change() returns trigger language plpgsql as $$
begin
  raise exception 'movements is append-only';
end $$;
create trigger movements_immutable before update or delete on projection.movements
  for each row execute function projection.forbid_movement_change();

drop function if exists projection.rebuild_payment_read_model();
create function projection.rebuild_payment_read_model() returns integer language plpgsql as $$
declare n integer;
begin
  delete from projection.payment_read_model;
  insert into projection.payment_read_model
    (payment_id, merchant_id, amount_cents, currency, status, payment_created_at, last_event_id, updated_at)
  select h.aggregate_id, (h.payload->>'merchant_id')::uuid, (h.payload->>'amount_cents')::bigint,
         h.payload->>'currency', h.payload->>'status', (h.payload->>'created_at')::timestamptz, h.event_id, now()
  from projection.event_history h where h.event_type = 'payment.created'
  on conflict (payment_id) do nothing;

  update projection.payment_read_model m
     set status = s.status, last_event_id = s.event_id, updated_at = now()
    from (select distinct on (aggregate_id) aggregate_id, event_id, payload->>'status' as status
            from projection.event_history
           where event_type in ('payment.captured', 'payment.failed')
           order by aggregate_id, event_created_at desc, event_id desc) s
   where s.aggregate_id = m.payment_id;

  update projection.payment_read_model m
     set refunded_cents = r.total
    from (select aggregate_id, sum((payload->>'amount_cents')::bigint) as total
            from projection.event_history where event_type = 'payment.refunded' group by 1) r
   where r.aggregate_id = m.payment_id;

  select count(*) into n from projection.payment_read_model;
  return n;
end $$;

-- Idempotent catch-up of the ledger from preserved history (movements cannot be deleted).
create function projection.backfill_movements() returns integer language plpgsql as $$
declare n integer;
begin
  insert into projection.movements
    (movement_id, payment_id, merchant_id, movement_type, amount_cents, currency, occurred_at, refund_id)
  select h.event_id, h.aggregate_id, (h.payload->>'merchant_id')::uuid,
         case h.event_type when 'payment.captured' then 'CAPTURE' else 'REFUND' end,
         (h.payload->>'amount_cents')::bigint, h.payload->>'currency',
         (h.payload->>'occurred_at')::timestamptz, nullif(h.payload->>'refund_id', '')::uuid
  from projection.event_history h where h.event_type in ('payment.captured', 'payment.refunded')
  on conflict (movement_id) do nothing;
  get diagnostics n = row_count;
  return n;
end $$;

insert into app.schema_migrations (version) values ('006_movements') on conflict do nothing;
