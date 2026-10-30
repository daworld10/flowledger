select movement_id, payment_id, merchant_id, movement_type, amount_cents, currency, occurred_at,
       (occurred_at at time zone 'UTC')::date as occurred_date, refund_id
from {{ source('projection', 'movements') }}
where currency = 'USD'
