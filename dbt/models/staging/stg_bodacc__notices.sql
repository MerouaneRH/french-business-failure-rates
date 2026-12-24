with source as (
    select
        *,
        -- Some dates hold non-breaking or double spaces.
        replace(trim(replace(judgment_date, chr(160), ' ')), '  ', ' ') as judgment_date_label
    from {{ source('raw', 'bodacc_notices') }}
)

select
    id as notice_id,
    notice_type,
    previous_notice_id,
    siren,
    siren_issue,
    -- The department published by BODACC is the one of the court, which can judge companies of a
    -- neighbouring department: almost half of the notices of Belfort (90).
    company_department_code,
    -- 985 is the former code of Mayotte
    case department_code when '985' then '976' else department_code end as court_department_code,
    judgment_text_type,
    published_on as source_published_on,
    _source_file as source_file,
    _loaded_at as loaded_at,
    -- A notice without a SIREN cannot be linked to others: it stands for its own company.
    coalesce(siren, 'notice:' || id) as company_key,
    {{ repair_encoding('judgment_family') }} as judgment_family,
    {{ repair_encoding('judgment_nature') }} as judgment_nature,
    {{ parse_judgment_date('judgment_date_label') }} as judged_on,
    judgment_date_label is not null as has_judgment_date
from source
