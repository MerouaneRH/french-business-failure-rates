-- Latest known state of the companies named in at least one notice. The 29 million others are left
-- out: they are not needed, and a SIREN can be personal data.
with companies as (
    select distinct siren from {{ ref('int_bodacc__notices') }}
    where siren is not null and not is_withdrawn
),

-- The latest file, unless an older one must be replayed in the snapshot (see snap_companies).
chosen as (
    select max(stock_date) as stock_date from {{ ref('stg_sirene__legal_units') }}
    where stock_date <= cast('{{ var("stock_date", "9999-12-31") }}' as date)
)

select
    units.siren,
    units.stock_date,
    units.diffusion_status,
    units.administrative_status,
    units.legal_category,
    units.headcount_band,
    units.activity_code,
    units.activity_nomenclature,
    units.activity_code_naf25,
    {{ legal_form('units.legal_category') }} as legal_form,
    -- The register holds creations in year 1 and in the future.
    case
        when units.created_on between cast('1800-01-01' as date) and units.stock_date
            then units.created_on
    end as created_on
from {{ ref('stg_sirene__legal_units') }} as units
inner join chosen on units.stock_date = chosen.stock_date
inner join companies on units.siren = companies.siren
