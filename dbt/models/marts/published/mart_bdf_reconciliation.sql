-- Our count against the published one, for France by sector and for each department.
-- identified: companies with a SIREN. counted: what the rates use, so all sectors together also
-- hold the notices without a SIREN.
with published as (
    select * from {{ ref('stg_bdf__published_failures') }}
),

dated as (
    select
        *,
        cast(last_day(judged_on) as date) as month_end
    from {{ ref('int_counted_failures') }}
),

monthly as (
    select
        month_end,
        department_code,
        sector_code,
        count(*) as counted,
        sum(case when is_identified then 1 else 0 end) as identified
    from dated
    group by month_end, department_code, sector_code
),

grouped as (
    select
        month_end,
        coalesce(department_code, 'ALL') as department_code,
        coalesce(sector_code, 'ALL') as sector_code,
        sum(counted) as counted,
        sum(identified) as identified
    from monthly
    group by grouping sets (
        (month_end, department_code),
        (month_end, sector_code),
        (month_end)
    )
),

compared as (
    select
        published.period_end,
        published.department_code,
        published.sector_code,
        published.published_failures,
        coalesce(sum(grouped.identified), 0) as identified_failures,
        coalesce(sum(grouped.counted), 0) as counted_failures
    from published
    left join grouped
        on
            published.department_code = grouped.department_code
            and published.sector_code = grouped.sector_code
            and published.period_end >= grouped.month_end
            and datediff('month', grouped.month_end, published.period_end) < 12
    group by
        published.period_end,
        published.department_code,
        published.sector_code,
        published.published_failures
)

select
    period_end,
    department_code,
    sector_code,
    cast(published_failures as integer) as published_failures,
    cast(identified_failures as integer) as identified_failures,
    cast(
        100.0 * (identified_failures - published_failures) / nullif(published_failures, 0)
        as double
    ) as identified_gap_pct,
    cast(counted_failures as integer) as counted_failures,
    cast(
        100.0 * (counted_failures - published_failures) / nullif(published_failures, 0) as double
    ) as counted_gap_pct
from compared
