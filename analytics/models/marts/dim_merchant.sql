select id as merchant_id, name as merchant_name from {{ source('app', 'merchants') }}
