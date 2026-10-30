select event_id, event_type, aggregate_id as payment_id, (payload->>'attempt_number')::int as attempt_number,
       (payload->>'merchant_id')::uuid as merchant_id
from {{ ref('stg_event_history') }}
where event_type in ('payment.captured', 'payment.failed')
