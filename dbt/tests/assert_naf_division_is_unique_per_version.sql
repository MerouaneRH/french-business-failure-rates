select
    naf_version,
    naf_division
from {{ ref('naf_division_sector') }}
group by naf_version, naf_division
having count(*) > 1
