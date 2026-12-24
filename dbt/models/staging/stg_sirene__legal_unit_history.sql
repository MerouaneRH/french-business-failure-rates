select
    siren,
    administrative_status,
    legal_category,
    activity_code,
    activity_nomenclature,
    -- INSEE leaves the first start empty, and the end of the current period too.
    cast(split_part(split_part(_source_file, 'stock_date=', 2), '/', 1) as date) as stock_date,
    coalesce(valid_from, cast('0001-01-01' as date)) as valid_from,
    coalesce(valid_to, cast('9999-12-31' as date)) as valid_to
from {{ source('raw', 'sirene_legal_unit_history') }}
