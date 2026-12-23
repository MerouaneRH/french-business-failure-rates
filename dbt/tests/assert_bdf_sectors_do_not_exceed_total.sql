-- The published total also counts companies of unknown sector, so sectors may only sum to less.
select
    period_end,
    sum(case when sector_code != 'TOTAL' then failures_12m else 0 end) as sector_sum,
    sum(case when sector_code = 'TOTAL' then failures_12m else 0 end) as published_total
from {{ ref('bdf_published_failures') }}
group by period_end
having
    sum(case when sector_code != 'TOTAL' then failures_12m else 0 end)
    > sum(case when sector_code = 'TOTAL' then failures_12m else 0 end)
