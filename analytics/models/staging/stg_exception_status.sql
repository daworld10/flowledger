select id as exception_id, exception_type, status, detected_at, last_event_at, file_id, movement_id
from {{ source('recon', 'exception_status') }}
