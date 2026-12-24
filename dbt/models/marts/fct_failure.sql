-- One row per failure of an identified company, described as it was on the day of the judgment.
with failures as (
    select * from {{ ref('int_failures') }}
    where failure_number > 0 and siren is not null
)

select
    failures.notice_id as failure_id,
    failures.siren,
    failures.failure_number,
    coalesce(versions.company_version_key, 'unknown') as company_version_key,
    -- Codes older than NAF Rev. 2 have no published sector: the latest code is used instead.
    coalesce(versions.sector_code, companies.sector_code, 'OTHER') as sector_code,
    case
        when versions.sector_code is not null then 'judgment_date'
        when companies.sector_code != 'OTHER' then 'latest'
        else 'unknown'
    end as sector_source,
    failures.department_code,
    failures.department_source,
    failures.judged_on,
    failures.published_on,
    failures.procedure_type,
    failures.judgment_role = 'restart' as is_plan_failure,
    cast(
        case
            when companies.created_on <= failures.judged_on
                then datediff('month', companies.created_on, failures.judged_on)
        end as integer
    ) as age_in_months
from failures
left join {{ ref('dim_company') }} as versions
    on
        failures.siren = versions.siren
        and failures.judged_on between versions.valid_from and versions.valid_to
left join {{ ref('int_companies') }} as companies on failures.siren = companies.siren
