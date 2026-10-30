select m.movement_id, m.line_id, m.file_id, m.run_id, m.matched_at, f.merchant_id, f.settlement_date, f.first_seen_at
from {{ source('recon', 'matches') }} m
join {{ source('recon', 'settlement_files') }} f on f.id = m.file_id
