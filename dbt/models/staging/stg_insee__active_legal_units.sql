select
    stock_year,
    department_code,
    activity_code,
    left(activity_code, 2) as naf_division,
    active_legal_units,
    -- 205 cells are confidential and 2,034 are missing: they are empty, not zero.
    active_legal_units is null as is_missing
from {{ source('raw', 'insee_active_legal_units') }}
