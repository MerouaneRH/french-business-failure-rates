-- Each notice with the first notice of its chain. A correction can correct another correction (123
-- cases, 6 of them twice), and a cancellation can target a correction.
with notices as (
    select * from {{ ref('int_bodacc__notices') }}
),

corrections as (
    select
        notice_id,
        max(previous_notice_id) as previous_notice_id
    from notices
    where notice_type = 'rectificatif' and previous_notice_id is not null
    group by notice_id
)

select
    notices.*,
    coalesce(
        grandparent.previous_notice_id,
        parent.previous_notice_id,
        notices.previous_notice_id,
        notices.notice_id
    ) as original_id
from notices
left join corrections as parent on notices.previous_notice_id = parent.notice_id
left join corrections as grandparent on parent.previous_notice_id = grandparent.notice_id
