{{ config(
    materialized='incremental',
    incremental_strategy='append',
    on_schema_change='fail',
    full_refresh=false
) }}

-- One line per measure and per run. The history shows when the quality of a source changes.
with judgments as (
    select
        count(*) as judgments,
        count(siren) as judgments_with_siren
    from {{ ref('int_bodacc__judgments') }}
),

notices as (
    select
        count(*) as notices,
        sum(case when is_withdrawn then 1 else 0 end) as withdrawn_notices,
        max(source_published_on) as last_published_on
    from {{ ref('int_bodacc__notices') }}
),

failures as (
    select
        count(*) as failures,
        sum(case when company_version_key = 'unknown' then 1 else 0 end) as unknown_companies,
        sum(case when department_source = 'court' then 1 else 0 end) as department_of_court,
        sum(case when sector_source = 'last_known' then 1 else 0 end) as sector_last_known,
        sum(case when sector_source = 'unknown' then 1 else 0 end) as sector_unknown
    from {{ ref('fct_failure') }}
),

rejected as (
    select
        reject_reason,
        count(*) as notices
    from {{ ref('rejected_notices') }}
    group by reject_reason
),

gap as (
    select * from {{ ref('mart_bdf_reconciliation') }}
    where
        period_end
        = (select max(latest.period_end) from {{ ref('mart_bdf_reconciliation') }} as latest)
),

measures as (
    select
        'notices' as measure,
        cast(notices as double) as measured_value
    from notices
    union all
    select
        'withdrawn_notices' as measure,
        cast(withdrawn_notices as double) as measured_value
    from notices
    union all
    select
        'days_since_last_publication' as measure,
        cast(cast('{{ run_started_at }}' as date) - last_published_on as double) as measured_value
    from notices
    union all
    select
        'judgments' as measure,
        cast(judgments as double) as measured_value
    from judgments
    union all
    select
        'judgments_with_siren_pct' as measure,
        cast(100.0 * judgments_with_siren / nullif(judgments, 0) as double) as measured_value
    from judgments
    union all
    select
        'failures' as measure,
        cast(failures as double) as measured_value
    from failures
    union all
    select
        'failures_of_unknown_company' as measure,
        cast(unknown_companies as double) as measured_value
    from failures
    union all
    select
        'failures_with_court_department' as measure,
        cast(department_of_court as double) as measured_value
    from failures
    union all
    select
        'failures_with_last_known_sector' as measure,
        cast(sector_last_known as double) as measured_value
    from failures
    union all
    select
        'failures_without_sector' as measure,
        cast(sector_unknown as double) as measured_value
    from failures
    union all
    select
        'bdf_gap_identified_pct' as measure,
        identified_gap_pct as measured_value
    from gap
    where department_code = 'ALL' and sector_code = 'ALL'
    union all
    select
        'bdf_gap_counted_pct' as measure,
        counted_gap_pct as measured_value
    from gap
    where department_code = 'ALL' and sector_code = 'ALL'
    union all
    select
        'bdf_mean_department_gap_pct' as measure,
        avg(abs(counted_gap_pct)) as measured_value
    from gap
    where department_code != 'ALL'
    union all
    select
        'rejected_' || reject_reason as measure,
        cast(notices as double) as measured_value
    from rejected
)

select
    '{{ invocation_id }}' as run_id,
    cast('{{ run_started_at }}' as timestamp) as run_at,
    measure,
    measured_value
from measures
