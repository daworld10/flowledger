-- Grain: UTC day of the evaluated event x rule. Advisory flags only, not proven fraud (METRICS.md #5).
select event_date as day, rule_id,
       count(*) as evaluations,
       count(*) filter (where outcome = 'FLAG') as flag_count,
       count(distinct payment_id) filter (where outcome = 'FLAG') as flagged_payments
from {{ ref('stg_risk_evaluations') }}
group by event_date, rule_id
