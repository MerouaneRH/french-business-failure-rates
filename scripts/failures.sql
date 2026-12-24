-- Failure episodes from the table landing_notice (DuckDB). Used by count_failures.py.

create macro repair(label) as
    replace(replace(replace(replace(label, 'Ã©', 'é'), 'Ã¨', 'è'), 'Ã§', 'ç'), 'Ã´', 'ô');

create macro french_date(label) as try_cast(
    regexp_extract(label, '([0-9]{4})$', 1) || '-'
    || lpad(cast(list_position(['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre'], lower(regexp_extract(label, '^[0-9]+(?:er)? +([^ ]+) ', 1)))
        as varchar), 2, '0') || '-'
    || lpad(regexp_extract(label, '^([0-9]+)', 1), 2, '0') as date);

create macro swap_day_month(day_value) as try_cast(strftime(day_value, '%Y-%d-%m') as date);

create table notice as
select
    id, notice_type, previous_notice_id, siren, department_code, judgment_text_type,
    repair(judgment_family) as family,
    repair(judgment_nature) as nature,
    published_on as source_published_on,
    coalesce(
        try_cast(judgment_date as date), french_date(trim(replace(judgment_date, chr(160), ' ')))
    ) as judged_on
from landing_notice;

-- The last correction of a notice replaces its content; a cancelled notice disappears.
create table current_notice as
with correction as (
    select * from notice
    where notice_type = 'rectificatif' and previous_notice_id is not null
    qualify row_number() over (partition by previous_notice_id order by id desc) = 1
),
merged as (
    select
        n.id,
        n.source_published_on,
        coalesce(c.siren, n.siren) as siren,
        coalesce(c.department_code, n.department_code) as department_code,
        coalesce(c.family, n.family) as family,
        coalesce(c.nature, n.nature) as nature,
        coalesce(c.judged_on, n.judged_on) as judged_on,
        case
            when c.nature is null then n.judgment_text_type else c.judgment_text_type
        end as text_type
    from notice as n
    left join correction as c on c.previous_notice_id = n.id
    where n.notice_type = 'annonce'
        and n.id not in (
            select previous_notice_id from notice
            where notice_type = 'annulation' and previous_notice_id is not null
        )
)
select
    *,
    case
        when judged_on > source_published_on
            and swap_day_month(source_published_on) - judged_on between 0 and 120
            then swap_day_month(source_published_on)
        else source_published_on
    end as published_on
from merged;

create table event as
with typed as (
    select
        *,
        case
            when text_type is not null then case text_type
                when 'opening_liquidation' then 'start'
                when 'opening_redressement' then 'start'
                when 'plan_resolution' then 'restart'
                when 'liquidation_unspecified' then 'unclear_start'
                when 'plan' then 'end'
                when 'closure' then 'end'
            end
            when family = 'Jugement d''ouverture' and nature ilike 'Jugement d''ouverture%'
                and (nature ilike '%redressement%' or nature ilike '%liquidation%') then 'start'
            when family = 'Jugement d''ouverture' and nature ilike 'Jugement d''extension%'
                and (nature ilike '%redressement%' or nature ilike '%liquidation%') then 'start'
            when nature ilike 'Jugement prononçant la résolution%'
                and (nature ilike '%liquidation%' or nature ilike '%redressement judiciaire')
                then 'restart'
            when nature ilike '%conversion%' and nature ilike '%procédure de sauvegarde%'
                then 'start'
            when nature ilike 'Jugement de plan de redressement%' then 'end'
            when family = 'Jugement de clôture' then 'end'
        end as role
    from current_notice
)
select * from typed where role is not null and judged_on is not null;

-- A start only counts when no episode is open: a liquidation after a redressement is the same
-- failure. An unclear start follows the same rule, so an unlabelled conversion is not a new failure.
create table failure as
with ordered as (
    select
        *,
        lag(role) over (
            partition by siren
            order by judged_on, case role when 'end' then 0 when 'restart' then 1 else 2 end, id
        ) as previous_role
    from event
    where siren is not null
)
select id, siren, department_code, judged_on, role from ordered
where role != 'end'
    and (
        previous_role is null
        or previous_role = 'end'
        or (role = 'restart' and previous_role != 'restart')
    )
union all
select id, null, department_code, judged_on, role from event
where siren is null and role in ('start', 'restart');
