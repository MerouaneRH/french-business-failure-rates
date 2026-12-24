{{ config(enabled=var('full_data')) }}
-- A correct total can hide wrong departments: this check would have caught the department of the
-- court being read as the one of the company.
with latest as (
    select max(period_end) as period_end from {{ ref('mart_bdf_reconciliation') }}
),

departments as (
    select
        gaps.department_code,
        gaps.published_failures,
        gaps.counted_gap_pct,
        avg(abs(gaps.counted_gap_pct)) over () as mean_gap_pct
    from {{ ref('mart_bdf_reconciliation') }} as gaps
    inner join latest on gaps.period_end = latest.period_end
    where gaps.department_code != 'ALL'
)

select * from departments
where
    mean_gap_pct > 4
    or (published_failures >= 100 and abs(counted_gap_pct) > 25)
