-- Independent statement of the NAF Rev. 2 sections, to catch a division put in the wrong sector.
with mapping as (
    select
        naf_division,
        sector_code,
        in_scope,
        cast(naf_division as integer) as division
    from {{ ref('naf_division_sector') }}
    where naf_version = 'NAFRev2'
),

expected as (
    select
        naf_division,
        sector_code,
        in_scope,
        case
            when division between 1 and 3 then 'AZ'
            when division between 5 and 39 then 'BE'
            when division between 41 and 43 then 'FZ'
            when division between 45 and 47 then 'G'
            when division between 49 and 53 then 'H'
            when division between 55 and 56 then 'I'
            when division between 58 and 63 then 'JZ'
            when division between 64 and 66 then 'KZ'
            when division = 68 then 'LZ'
            when division between 69 and 82 then 'MN'
            when division between 85 and 96 then 'PS'
            else 'OTHER'
        end as expected_sector
    from mapping
)

select
    naf_division,
    sector_code,
    expected_sector,
    in_scope
from expected
where
    sector_code != expected_sector
    or in_scope != (expected_sector not in ('AZ', 'OTHER'))
