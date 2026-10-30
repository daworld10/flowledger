-- Grain: UTC day x merchant. Only finished attempts (SUCCEEDED/FAILED); rate is NULL when none (METRICS.md #1).
select created_date as day, merchant_id,
       count(*) filter (where status = 'SUCCEEDED') as succeeded_attempts,
       count(*) filter (where status = 'FAILED') as failed_attempts,
       count(*) as finished_attempts,
       round(count(*) filter (where status = 'SUCCEEDED')::numeric / nullif(count(*), 0), 4) as attempt_success_rate
from {{ ref('stg_payment_attempts') }}
where status in ('SUCCEEDED', 'FAILED')
group by created_date, merchant_id
