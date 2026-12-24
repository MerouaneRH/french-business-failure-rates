{# Each version must start on the day after the end of the previous one. #}
{% test no_overlap_or_gap(model, key, valid_from, valid_to) %}
with versions as (
    select
        {{ key }} as entity,
        {{ valid_from }} as valid_from,
        {{ valid_to }} as valid_to,
        lead({{ valid_from }}) over (
            partition by {{ key }} order by {{ valid_from }}
        ) as next_valid_from
    from {{ model }}
    where {{ key }} is not null
)

select * from versions
where valid_from > valid_to or next_valid_from != valid_to + 1
{% endtest %}
