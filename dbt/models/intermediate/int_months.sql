-- Months that a rate can cover. The last ones are provisional: some judgments are not published
-- yet.
with publication as (
    select max(source_published_on) as last_published_on from {{ ref('int_bodacc__notices') }}
    where not is_withdrawn
)

select
    dates.month_start,
    dates.month_end,
    dates.year_number,
    publication.last_published_on,
    publication.last_published_on - dates.month_end
    < {{ var('complete_after_days') }} as is_provisional
from {{ ref('dim_date') }} as dates
cross join publication
where dates.is_month_end and dates.month_end <= publication.last_published_on
