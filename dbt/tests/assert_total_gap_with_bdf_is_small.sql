{{ config(enabled=var('full_data')) }}
-- With every notice counted, the total must stay within 3% of Banque de France. The gap on
-- identified companies alone is larger and expected.
select *
from {{ ref('mart_bdf_reconciliation') }}
where sector_code = 'TOTAL' and (all_gap_pct is null or abs(all_gap_pct) > 3)
