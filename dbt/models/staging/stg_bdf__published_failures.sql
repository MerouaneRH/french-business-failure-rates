select
    department_code,
    sector_code,
    period_end,
    failures_12m as published_failures
from {{ source('raw', 'bdf_published_failures') }}
