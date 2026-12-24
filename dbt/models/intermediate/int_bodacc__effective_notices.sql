-- What each notice says today: the last correction replaces its content, a cancelled one
-- disappears.
with notices as (
    select * from {{ ref('int_bodacc__linked_notices') }}
    where not is_withdrawn
),

cancellations as (
    select distinct previous_notice_id from notices
    where notice_type = 'annulation' and previous_notice_id is not null
),

corrections as (
    select notices.* from notices
    left join cancellations on notices.notice_id = cancellations.previous_notice_id
    where
        notices.notice_type = 'rectificatif'
        and notices.previous_notice_id is not null
        and cancellations.previous_notice_id is null
    qualify row_number() over (
        partition by notices.original_id
        order by notices.source_published_on desc, notices.notice_id desc
    ) = 1
),

corrected as (
    select
        original.notice_id,
        original.source_published_on,
        coalesce(correction.siren, original.siren) as siren,
        case
            when coalesce(correction.siren, original.siren) is null then original.siren_issue
        end as siren_issue,
        coalesce(
            correction.company_department_code, original.company_department_code
        ) as company_department_code,
        coalesce(
            correction.court_department_code, original.court_department_code
        ) as court_department_code,
        coalesce(correction.judgment_family, original.judgment_family) as judgment_family,
        coalesce(correction.judgment_nature, original.judgment_nature) as judgment_nature,
        coalesce(correction.judged_on, original.judged_on) as judged_on,
        case
            when correction.judgment_nature is null then original.judgment_text_type
            else correction.judgment_text_type
        end as judgment_text_type,
        correction.notice_id as correction_id
    from notices as original
    left join corrections as correction
        on original.notice_id = correction.original_id
    left join cancellations
        on original.notice_id = cancellations.previous_notice_id
    where
        original.notice_type = 'annonce'
        and cancellations.previous_notice_id is null
),

swapped as (
    select
        *,
        {{ swap_day_month('source_published_on') }} as swapped_published_on
    from corrected
)

select
    notice_id,
    siren,
    siren_issue,
    coalesce(company_department_code, court_department_code) as department_code,
    case when company_department_code is null then 'court' else 'company' end as department_source,
    judgment_family,
    judgment_nature,
    judgment_text_type,
    judged_on,
    correction_id,
    coalesce(siren, 'notice:' || notice_id) as company_key,
    -- Day and month are swapped in many publication dates before 2017. The swap is undone when the
    -- judgment would otherwise come after its own publication.
    case
        when
            judged_on > source_published_on
            and swapped_published_on - judged_on between 0 and 120
            then swapped_published_on
        else source_published_on
    end as published_on
from swapped
