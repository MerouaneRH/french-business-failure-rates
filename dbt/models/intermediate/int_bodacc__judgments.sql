-- Judgments that start, restart or end a failure. Everything else (claims, sauvegarde, pursuit of
-- activity) has no role and is left out.
with typed as (
    select
        *,
        case
            when judgment_text_type is not null
                then
                    case judgment_text_type
                        when 'opening_liquidation' then 'start'
                        when 'opening_redressement' then 'start'
                        when 'plan_resolution' then 'restart'
                        when 'liquidation_unspecified' then 'unclear_start'
                        when 'plan' then 'end'
                        when 'closure' then 'end'
                    end
            when
                judgment_family = 'Jugement d''ouverture'
                and (
                    judgment_nature ilike 'Jugement d''ouverture%'
                    or judgment_nature ilike 'Jugement d''extension%'
                )
                and (
                    judgment_nature ilike '%redressement%' or judgment_nature ilike '%liquidation%'
                )
                then 'start'
            when
                judgment_nature ilike 'Jugement prononçant la résolution%'
                and (
                    judgment_nature ilike '%liquidation%'
                    or judgment_nature ilike '%redressement judiciaire'
                )
                then 'restart'
            when
                judgment_nature ilike '%conversion%'
                and judgment_nature ilike '%procédure de sauvegarde%'
                then 'start'
            when judgment_nature ilike 'Jugement de plan de redressement%' then 'end'
            when judgment_family = 'Jugement de clôture' then 'end'
            -- the debtor could pay everyone, or the opening was withdrawn by the court
            when judgment_nature ilike 'Jugement mettant fin à la procédure de redressement%'
                then 'end'
            when judgment_family = 'Rétractation sur tierce opposition' then 'end'
        end as judgment_role
    from {{ ref('int_bodacc__effective_notices') }}
)

select
    *,
    case
        when judged_on is null then 'missing_judgment_date'
        when judged_on > published_on then 'judged_after_publication'
        when published_on - judged_on > 1095 then 'judged_long_before_publication'
    end as date_issue,
    case
        when judgment_text_type like '%liquidation%' then 'liquidation'
        when judgment_text_type like '%redressement%' then 'redressement'
        when judgment_nature ilike '%liquidation%' then 'liquidation'
        when judgment_nature ilike '%redressement%' then 'redressement'
        else 'unknown'
    end as procedure_type
from typed
where judgment_role is not null
