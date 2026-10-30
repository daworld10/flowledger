-- Grain: UTC day x merchant. Payment volume in USD cents, not revenue (see analytics/METRICS.md #2-#4).
select occurred_date as day, merchant_id,
       coalesce(sum(amount_cents) filter (where movement_type = 'CAPTURE'), 0)::bigint as captured_amount_cents,
       coalesce(sum(amount_cents) filter (where movement_type = 'REFUND'), 0)::bigint as refunded_amount_cents,
       (coalesce(sum(amount_cents) filter (where movement_type = 'CAPTURE'), 0)
        - coalesce(sum(amount_cents) filter (where movement_type = 'REFUND'), 0))::bigint as net_captured_amount_cents,
       count(*) filter (where movement_type = 'CAPTURE') as capture_count,
       count(*) filter (where movement_type = 'REFUND') as refund_count
from {{ ref('stg_movements') }}
group by occurred_date, merchant_id
