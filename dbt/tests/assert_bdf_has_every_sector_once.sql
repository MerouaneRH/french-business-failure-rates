-- Each published period needs the 11 sectors and the total, exactly once each.
select
    period_end,
    count(*) as line_count,
    count(distinct sector_code) as sector_count
from {{ ref('bdf_published_failures') }}
group by period_end
having count(*) != 12 or count(distinct sector_code) != 12
