{{ config(enabled=var('full_data')) }}
-- Every month since the end of 2010, the total must stay within 3% of the published one.
select *
from {{ ref('mart_bdf_reconciliation') }}
where
    department_code = 'ALL'
    and sector_code = 'ALL'
    and period_end >= '2010-12-31'
    and (counted_gap_pct is null or abs(counted_gap_pct) > 3)
