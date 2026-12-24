-- One row per failure of an identified company, described as it was on the day of the judgment.
with failures as (
    select * from {{ ref('int_failures') }}
    where failure_number > 0 and siren is not null
),

-- Codes of another nomenclature have no published sector: older ones before 2008, and NAF 2025
-- from 2027-01-05. The last NAF Rev. 2 code of the company is used instead.
last_known_sectors as (
    select
        siren,
        sector_code
    from {{ ref('dim_company') }}
    where sector_code is not null and siren is not null
    qualify row_number() over (partition by siren order by valid_from desc) = 1
)

select
    failures.notice_id as failure_id,
    failures.siren,
    failures.failure_number,
    coalesce(versions.company_version_key, 'unknown') as company_version_key,
    coalesce(versions.sector_code, last_known_sectors.sector_code, 'OTHER') as sector_code,
    case
        when versions.sector_code is not null then 'judgment_date'
        when last_known_sectors.sector_code is not null then 'last_known'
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
                then
                    datediff('month', companies.created_on, failures.judged_on)
                    - case
                        when
                            extract(day from failures.judged_on)
                            < extract(day from companies.created_on)
                            then 1
                        else 0
                    end
        end as integer
    ) as age_in_months
from failures
left join {{ ref('dim_company') }} as versions
    on
        failures.siren = versions.siren
        and failures.judged_on between versions.valid_from and versions.valid_to
left join {{ ref('int_companies') }} as companies on failures.siren = companies.siren
left join last_known_sectors on failures.siren = last_known_sectors.siren
