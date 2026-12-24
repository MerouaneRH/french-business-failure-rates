select
    sector.sector_code,
    sector.sector_name,
    coalesce(max(case when mapping.in_scope then 1 else 0 end), 0) = 1 as has_rate
from {{ ref('sector') }} as sector
left join {{ ref('naf_division_sector') }} as mapping on sector.sector_code = mapping.sector_code
group by sector.sector_code, sector.sector_name
