-- Notices that a rate cannot use, with the reason. One notice can have several reasons.
with judgments as (
    select * from {{ ref('int_bodacc__judgments') }}
),

notices as (
    select * from {{ ref('int_bodacc__notices') }}
    where not is_withdrawn
),

known_companies as (
    select siren from {{ ref('int_companies') }}
),

reasons as (
    select
        notice_id,
        siren_issue as reject_reason
    from judgments
    where siren is null

    union all

    select
        notice_id,
        'may_be_a_private_individual' as reject_reason
    from judgments
    where siren is null and department_code in ('57', '67', '68')

    union all

    select
        judgments.notice_id,
        'unknown_siren' as reject_reason
    from judgments
    left join known_companies on judgments.siren = known_companies.siren
    where judgments.siren is not null and known_companies.siren is null

    union all

    select
        notice_id,
        date_issue as reject_reason
    from judgments
    where date_issue is not null

    union all

    select
        child.notice_id,
        case child.notice_type
            when 'annulation' then 'cancels_unknown_notice'
            else 'corrects_unknown_notice'
        end as reject_reason
    from notices as child
    left join notices as original on child.previous_notice_id = original.notice_id
    where child.notice_type != 'annonce' and original.notice_id is null
)

select
    reasons.notice_id,
    reasons.reject_reason,
    judgments.judgment_role,
    notices.court_department_code,
    notices.judged_on,
    notices.source_published_on,
    notices.source_file
from reasons
inner join notices on reasons.notice_id = notices.notice_id
left join judgments on reasons.notice_id = judgments.notice_id
