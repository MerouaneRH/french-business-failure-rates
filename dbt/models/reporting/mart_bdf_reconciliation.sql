-- Gap between our count and the figures published by Banque de France, by sector and in total.
with published as (
    select
        period_end,
        sector_code,
        failures_12m,
        cast(date_trunc('month', period_end) as date) as last_month_start
    from {{ ref('bdf_published_failures') }}
),

identified as (
    select
        judged_on,
        sector_code
    from {{ ref('fct_failure') }}
),

-- Failures without a SIREN have no sector: they only enter the total.
everything as (
    select judged_on from {{ ref('int_failures') }}
    where failure_number > 0
),

counted as (
    select
        published.period_end,
        published.sector_code,
        published.failures_12m,
        count(identified.judged_on) as identified_failures
    from published
    left join identified
        on
            published.period_end >= identified.judged_on
            and datediff('month', identified.judged_on, published.period_end) < 12
            and published.sector_code in (identified.sector_code, 'TOTAL')
    group by published.period_end, published.sector_code, published.failures_12m
),

total as (
    select
        published.period_end,
        count(*) as all_failures
    from published
    inner join everything
        on
            published.period_end >= everything.judged_on
            and datediff('month', everything.judged_on, published.period_end) < 12
    where published.sector_code = 'TOTAL'
    group by published.period_end
)

select
    counted.period_end,
    counted.sector_code,
    cast(counted.failures_12m as integer) as published_failures,
    cast(counted.identified_failures as integer) as identified_failures,
    cast(
        100.0 * (counted.identified_failures - counted.failures_12m) / counted.failures_12m
        as double
    ) as identified_gap_pct,
    cast(total.all_failures as integer) as all_failures,
    cast(
        100.0 * (total.all_failures - counted.failures_12m) / counted.failures_12m as double
    ) as all_gap_pct
from counted
left join total
    on counted.period_end = total.period_end and counted.sector_code = 'TOTAL'
