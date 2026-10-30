-- Fails if the source holds duplicate event ids (staging would hide them, so we also flag them).
select * from (
  select (select count(*) from {{ source('projection', 'event_history') }}) as raw_rows,
         (select count(*) from {{ ref('stg_event_history') }}) as deduped_rows,
         (select count(distinct event_id) from {{ source('projection', 'event_history') }}) as distinct_ids
) t where raw_rows <> deduped_rows or deduped_rows <> distinct_ids
