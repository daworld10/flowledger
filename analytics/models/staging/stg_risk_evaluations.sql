select e.id as evaluation_id, e.event_id, e.payment_id, e.rule_id, e.rule_version, e.outcome, e.reason, e.revision,
       h.event_created_at, (h.event_created_at at time zone 'UTC')::date as event_date
from {{ source('risk', 'current_evaluations') }} e
join {{ ref('stg_event_history') }} h on h.event_id = e.event_id
