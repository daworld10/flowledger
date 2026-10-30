select id as file_id, merchant_id, settlement_date, first_seen_at, line_count
from {{ source('recon', 'settlement_files') }}
