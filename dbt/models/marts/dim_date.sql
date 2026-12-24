-- Every day from 2005 to 2032: the first judgments published in 2008 can be up to three years old.
with digits as (
    select digit_values.column1 as digit
    from (values (0), (1), (2), (3), (4), (5), (6), (7), (8), (9)) as digit_values (column1)
),

numbers as (
    select
        units.digit
        + 10 * tens.digit
        + 100 * hundreds.digit
        + 1000 * thousands.digit as day_number
    from digits as units
    cross join digits as tens
    cross join digits as hundreds
    cross join digits as thousands
),

days as (
    select cast('2005-01-01' as date) + cast(day_number as integer) as date_day
    from numbers
)

select
    cast(date_day as date) as date_day,
    cast(extract(year from date_day) as integer) as year_number,
    cast(extract(month from date_day) as integer) as month_number,
    cast(date_trunc('month', date_day) as date) as month_start,
    cast(last_day(date_day) as date) as month_end,
    date_day = last_day(date_day) as is_month_end
from days
where date_day <= cast('2032-05-18' as date)
