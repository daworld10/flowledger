-- One row per event_id, even if the source ever held duplicates (keeps the earliest Kafka position).
select distinct on (event_id)
    event_id, event_type, aggregate_id, payload, event_created_at, kafka_partition, kafka_offset, received_at
from {{ source('projection', 'event_history') }}
order by event_id, kafka_partition, kafka_offset
