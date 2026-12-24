select
    siren,
    diffusion_status,
    created_on,
    administrative_status,
    headcount_band,
    activity_code,
    activity_nomenclature,
    activity_code_naf25,
    processed_at,
    -- The date of the file is only written in its path: sirene/legal_units/stock_date=2026-12-01/
    cast(split_part(split_part(_source_file, 'stock_date=', 2), '/', 1) as date) as stock_date,
    cast(legal_category as varchar) as legal_category
from {{ source('raw', 'sirene_legal_units') }}
