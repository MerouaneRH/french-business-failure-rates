-- Failures that belong to a company, with or without a SIREN. A notice without a SIREN has a
-- department but no sector.
select
    judged_on,
    department_code,
    sector_code,
    true as is_identified
from {{ ref('fct_failure') }}

union all

-- In these three departments, local law also allows the bankruptcy of private individuals (code de
-- commerce, article L670-1). Without a SIREN, they cannot be told from sole traders.
select
    judged_on,
    department_code,
    'UNKNOWN' as sector_code,
    false as is_identified
from {{ ref('int_failures') }}
where
    failure_number > 0
    and siren is null
    and department_code not in ('57', '67', '68')
