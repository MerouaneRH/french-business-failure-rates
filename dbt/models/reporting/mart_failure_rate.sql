-- Failures over 12 months for 100 active companies, by month, sector and department.
-- 'ALL' rows are computed from the counts, never by adding rates. All sectors together also hold
-- the failures without a SIREN: without them, some departments would look 20% safer.
with cells as (
    select distinct
        sector_code,
        department_code
    from {{ ref('int_active_stock') }}
    union distinct
    select distinct
        'UNKNOWN' as sector_code,
        department_code
    from {{ ref('int_active_stock') }}
),

last_stock as (
    select max(stock_year) as stock_year from {{ ref('int_active_stock') }}
),

monthly as (
    select
        cast(date_trunc('month', judged_on) as date) as month_start,
        sector_code,
        department_code,
        count(*) as failures
    from {{ ref('int_counted_failures') }}
    group by 1, 2, 3
),

-- A month without failure needs a row too, or the 12-month window would cover more than a year.
rolling as (
    select
        months.month_start,
        months.month_end,
        months.year_number,
        months.is_provisional,
        cells.sector_code,
        cells.department_code,
        sum(coalesce(monthly.failures, 0)) over (
            partition by cells.sector_code, cells.department_code
            order by months.month_start
            rows between 11 preceding and current row
        ) as failures_12m
    from {{ ref('int_months') }} as months
    cross join cells
    left join monthly
        on
            months.month_start = monthly.month_start
            and cells.sector_code = monthly.sector_code
            and cells.department_code = monthly.department_code
),

with_stock as (
    select
        rolling.*,
        least(rolling.year_number, last_stock.stock_year) as stock_year,
        stock.active_companies
    from rolling
    cross join last_stock
    left join {{ ref('int_active_stock') }} as stock
        on
            rolling.sector_code = stock.sector_code
            and rolling.department_code = stock.department_code
            and least(rolling.year_number, last_stock.stock_year) = stock.stock_year
    where rolling.month_start >= cast('{{ var("first_rate_month") }}' as date)
),

grouped as (
    select
        month_end,
        year_number,
        stock_year,
        is_provisional,
        coalesce(sector_code, 'ALL') as sector_code,
        coalesce(department_code, 'ALL') as department_code,
        sum(failures_12m) as failures_12m,
        sum(case when sector_code = 'UNKNOWN' then failures_12m else 0 end) as unidentified_12m,
        sum(active_companies) as active_companies
    from with_stock
    group by grouping sets (
        (month_end, year_number, stock_year, is_provisional, sector_code, department_code),
        (month_end, year_number, stock_year, is_provisional, sector_code),
        (month_end, year_number, stock_year, is_provisional, department_code),
        (month_end, year_number, stock_year, is_provisional)
    )
),

flagged as (
    select
        *,
        failures_12m between 1 and {{ var('smallest_published_count') }} - 1 as is_small_count
    from grouped
    where sector_code != 'UNKNOWN'
)

select
    month_end,
    sector_code,
    department_code,
    cast(active_companies as integer) as active_companies,
    cast(case when not is_small_count then failures_12m end as integer) as failures_12m,
    cast(
        case when not is_small_count then 100.0 * failures_12m / nullif(active_companies, 0) end
        as double
    ) as failure_rate_pct,
    cast(case when not is_small_count then unidentified_12m end as integer)
        as unidentified_failures_12m,
    is_small_count,
    is_provisional,
    cast(stock_year as integer) as stock_year,
    year_number > stock_year as is_stock_carried_forward
from flagged
