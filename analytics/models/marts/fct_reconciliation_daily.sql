-- Grain: merchant x UTC movement day, only for days that have an ingested settlement file (METRICS.md #6 and #8).
with file_days as (
    select distinct merchant_id, settlement_date from {{ ref('stg_settlement_files') }}
)
select m.merchant_id, m.occurred_date as day,
       count(*) as expected_movements,
       count(x.movement_id) as matched_movements,
       round(count(x.movement_id)::numeric / nullif(count(*), 0), 4) as reconciliation_match_rate,
       round(avg(extract(epoch from (x.first_seen_at - m.occurred_at)))::numeric, 1) as avg_settlement_delay_seconds,
       round(max(extract(epoch from (x.first_seen_at - m.occurred_at)))::numeric, 1) as max_settlement_delay_seconds
from {{ ref('stg_movements') }} m
join file_days d on d.merchant_id = m.merchant_id and d.settlement_date = m.occurred_date
left join {{ ref('stg_recon_matches') }} x on x.movement_id = m.movement_id
group by m.merchant_id, m.occurred_date
