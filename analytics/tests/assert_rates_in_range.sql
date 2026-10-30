select 'attempts' as src, attempt_success_rate as rate from {{ ref('fct_attempts_daily') }} where attempt_success_rate < 0 or attempt_success_rate > 1
union all
select 'reconciliation', reconciliation_match_rate from {{ ref('fct_reconciliation_daily') }} where reconciliation_match_rate < 0 or reconciliation_match_rate > 1
