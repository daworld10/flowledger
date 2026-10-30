-- Snapshot as of the dbt run time, by exception type (METRICS.md #7).
select exception_type,
       count(*) filter (where status = 'OPEN') as open_exceptions,
       count(*) filter (where status = 'RESOLVED') as resolved_exceptions,
       count(*) as total_exceptions,
       (now() at time zone 'utc') as as_of_utc
from {{ ref('stg_exception_status') }}
group by exception_type
