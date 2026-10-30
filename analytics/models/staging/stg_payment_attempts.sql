select a.id as attempt_id, a.payment_id, a.attempt_number, a.status, a.failure_reason, a.created_at,
       (a.created_at at time zone 'UTC')::date as created_date, p.merchant_id
from {{ source('app', 'payment_attempts') }} a
left join {{ source('projection', 'payment_read_model') }} p on p.payment_id = a.payment_id
