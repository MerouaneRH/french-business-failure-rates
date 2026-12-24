with stock as (
    select distinct department_code from {{ ref('stg_insee__active_legal_units') }}
)

select
    department.department_code,
    department.department_name,
    department.region_name,
    stock.department_code is not null as has_rate
from {{ ref('department') }} as department
left join stock on department.department_code = stock.department_code
