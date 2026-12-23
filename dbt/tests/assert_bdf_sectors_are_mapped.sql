select published.sector_code
from {{ ref('bdf_published_failures') }} as published
left join {{ ref('naf_division_sector') }} as mapping
    on published.sector_code = mapping.sector_code
where
    published.sector_code != 'TOTAL'
    and mapping.sector_code is null
