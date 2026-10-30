-- Known synthetic fixtures (tests/phase6_recon_setup.sh): returns a row for any mismatch.
with expected(prefix, c, r, n, rate) as (
  values ('Recon Test OK%', 39000, 2500, 36500, 1.0000), ('Recon Test BAD%', 26500, 1000, 25500, 0.6667)
), actual as (
  select d.merchant_name, m.captured_amount_cents as c, m.refunded_amount_cents as r, m.net_captured_amount_cents as n,
         q.reconciliation_match_rate as rate
  from {{ ref('fct_money_daily') }} m
  join {{ ref('dim_merchant') }} d on d.merchant_id = m.merchant_id
  left join {{ ref('fct_reconciliation_daily') }} q on q.merchant_id = m.merchant_id and q.day = m.day
  where d.merchant_name like 'Recon Test %'
)
select e.prefix, a.* from expected e
left join actual a on a.merchant_name like e.prefix
where a.merchant_name is null or a.c <> e.c or a.r <> e.r or a.n <> e.n or a.rate is distinct from e.rate
