-- SCD2: one row per company and period during which nothing changed, from the INSEE history.
with latest as (
    select max(stock_date) as stock_date from {{ ref('stg_sirene__legal_unit_history') }}
),

periods as (
    select
        dated.*,
        companies.created_on,
        dated.valid_to = cast('9999-12-31' as date) as is_current
    from {{ ref('stg_sirene__legal_unit_history') }} as dated
    inner join latest on dated.stock_date = latest.stock_date
    inner join {{ ref('int_companies') }} as companies on dated.siren = companies.siren
)

select
    periods.siren || ':' || cast(periods.valid_from as varchar) as company_version_key,
    periods.siren,
    periods.valid_from,
    periods.valid_to,
    periods.is_current,
    periods.administrative_status,
    periods.legal_category,
    {{ legal_form('periods.legal_category') }} as legal_form,
    periods.activity_code,
    periods.activity_nomenclature,
    sectors.sector_code,
    periods.created_on
from periods
left join {{ ref('naf_division_sector') }} as sectors
    on
        periods.activity_nomenclature = sectors.naf_version
        and left(periods.activity_code, 2) = sectors.naf_division

union all

-- Failures of a company missing from SIRENE point to this row instead of being lost.
select
    'unknown' as company_version_key,
    null as siren,
    cast('0001-01-01' as date) as valid_from,
    cast('9999-12-31' as date) as valid_to,
    true as is_current,
    null as administrative_status,
    null as legal_category,
    'unknown' as legal_form,
    null as activity_code,
    null as activity_nomenclature,
    null as sector_code,
    null as created_on
