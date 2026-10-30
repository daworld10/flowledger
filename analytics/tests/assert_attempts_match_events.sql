-- Fails if finished attempts disagree with the de-duplicated payment.captured / payment.failed events.
select * from (
  select (select coalesce(sum(succeeded_attempts), 0) from {{ ref('fct_attempts_daily') }}) as s,
         (select count(*) from {{ ref('stg_outcome_events') }} where event_type = 'payment.captured') as s_ev,
         (select coalesce(sum(failed_attempts), 0) from {{ ref('fct_attempts_daily') }}) as f,
         (select count(*) from {{ ref('stg_outcome_events') }} where event_type = 'payment.failed') as f_ev
) t where s <> s_ev or f <> f_ev
