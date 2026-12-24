-- Share of the companies created in a year that failed at least once within N months.
-- A horizon appears only when the whole cohort has been followed for that long.
with latest as (
    select max(stock_date) as stock_date from {{ ref('stg_sirene__legal_units') }}
),

created as (
    select
        units.siren,
        units.created_on,
        cast(extract(year from units.created_on) as integer) as creation_year,
        {{ legal_form('units.legal_category') }} as legal_form
    from {{ ref('stg_sirene__legal_units') }} as units
    inner join latest on units.stock_date = latest.stock_date
    where
        units.created_on >= cast('{{ var("first_cohort_year") }}-01-01' as date)
        and units.created_on <= units.stock_date
),

cohorts as (
    select
        creation_year,
        legal_form,
        count(*) as companies
    from created
    group by creation_year, legal_form
),

first_failure_dates as (
    select
        created.siren,
        created.creation_year,
        created.legal_form,
        created.created_on,
        min(failures.judged_on) as judged_on
    from {{ ref('fct_failure') }} as failures
    inner join created on failures.siren = created.siren
    where failures.judged_on >= created.created_on
    group by created.siren, created.creation_year, created.legal_form, created.created_on
),

-- Smallest N such that the judgment comes at most N months after the creation: 5 January to
-- 6 February is 2 months, not 1.
first_failures as (
    select
        creation_year,
        legal_form,
        datediff('month', created_on, judged_on)
        + case
            when extract(day from judged_on) > extract(day from created_on) then 1
            else 0
        end as months_to_failure
    from first_failure_dates
),

last_month as (
    select max(month_end) as month_end from {{ ref('int_months') }}
    where not is_provisional
),

horizons as (
    select 6 * row_number() over (order by date_day) as months_since_creation
    from {{ ref('dim_date') }}
    qualify row_number() over (order by date_day) <= 40
),

followed as (
    select
        cohorts.creation_year,
        cohorts.legal_form,
        cohorts.companies,
        horizons.months_since_creation
    from cohorts
    cross join horizons
    cross join last_month
    where
        datediff(
            'month', cast(cohorts.creation_year || '-12-31' as date), last_month.month_end
        ) >= horizons.months_since_creation
)

select
    followed.creation_year,
    followed.legal_form,
    cast(followed.months_since_creation as integer) as months_since_creation,
    cast(followed.companies as integer) as companies,
    cast(count(first_failures.months_to_failure) as integer) as failed_companies,
    cast(
        100.0 * count(first_failures.months_to_failure) / followed.companies as double
    ) as failed_share_pct
from followed
left join first_failures
    on
        followed.creation_year = first_failures.creation_year
        and followed.legal_form = first_failures.legal_form
        and followed.months_since_creation >= first_failures.months_to_failure
group by
    followed.creation_year,
    followed.legal_form,
    followed.months_since_creation,
    followed.companies
