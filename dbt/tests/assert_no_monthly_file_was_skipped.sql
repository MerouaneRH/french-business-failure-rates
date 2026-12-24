-- Two SIRENE files loaded between two runs: the older one would never reach the snapshot.
select distinct units.stock_date
from {{ ref('stg_sirene__legal_units') }} as units
left join {{ ref('snap_companies') }} as versions on units.stock_date = versions.dbt_valid_from
where versions.dbt_valid_from is null
