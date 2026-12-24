{{ config(severity='warn') }}
-- SIRENE moves to NAF 2025 on 2027-01-05. Until the mapping has the new codes, recent failures
-- would silently lose their sector.
select
    count(*) as failures,
    sum(case when sector_code = 'OTHER' then 1 else 0 end) as without_sector
from {{ ref('fct_failure') }}
where judged_on >= (select max(latest.judged_on) - 365 from {{ ref('fct_failure') }} as latest)
having sum(case when sector_code = 'OTHER' then 1 else 0 end) > 0.02 * count(*)
