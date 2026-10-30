-- Fails (returns a row) if reporting totals differ from the movements ledger.
select * from (
  select (select coalesce(sum(captured_amount_cents), 0) from {{ ref('fct_money_daily') }}) as c,
         (select coalesce(sum(amount_cents), 0) from {{ source('projection', 'movements') }} where movement_type = 'CAPTURE' and currency = 'USD') as c_src,
         (select coalesce(sum(refunded_amount_cents), 0) from {{ ref('fct_money_daily') }}) as r,
         (select coalesce(sum(amount_cents), 0) from {{ source('projection', 'movements') }} where movement_type = 'REFUND' and currency = 'USD') as r_src
) t where c <> c_src or r <> r_src
