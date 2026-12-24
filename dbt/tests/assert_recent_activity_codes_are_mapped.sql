-- SIRENE moves to NAF 2025 on 2027-01-05. A company created after that has no NAF Rev. 2 code: its
-- failures would lose their sector, and leave the rates, until the mapping holds the new codes.
select
    count(*) as failures,
    sum(case when sector_code = 'OTHER' then 1 else 0 end) as without_sector
from {{ ref('fct_failure') }}
where judged_on >= (select max(latest.judged_on) - 365 from {{ ref('fct_failure') }} as latest)
having sum(case when sector_code = 'OTHER' then 1 else 0 end) > 0.02 * count(*)
