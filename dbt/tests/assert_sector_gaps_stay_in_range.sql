{{ config(enabled=var('full_data')) }}
-- Sectors miss the notices without a SIREN, so they are lower than the published figures. A sector
-- above them, or far below, means a wrong mapping.
select *
from {{ ref('mart_bdf_reconciliation') }}
where
    sector_code != 'ALL'
    and period_end = (
        select max(latest.period_end) from {{ ref('mart_bdf_reconciliation') }} as latest
    )
    and (identified_gap_pct > 2 or identified_gap_pct < -16)
