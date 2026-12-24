{# Notices of 2016 to 2018 hold accents read with the wrong encoding. #}
{% macro repair_encoding(label) -%}
    replace(replace(replace(replace({{ label }}, 'Ã©', 'é'), 'Ã¨', 'è'), 'Ã§', 'ç'), 'Ã´', 'ô')
{%- endmacro %}


{# Read "2012-03-05" as well as "5 mars 2012" and "1er mars 2012". Expects single spaces. #}
{% macro parse_judgment_date(label) -%}
    coalesce(
        try_cast({{ label }} as date),
        try_cast(
            split_part({{ label }}, ' ', 3) || '-'
            || case lower(split_part({{ label }}, ' ', 2))
                {% for month in [
                    'janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août',
                    'septembre', 'octobre', 'novembre', 'décembre'
                ] -%}
                when '{{ month }}' then '{{ '%02d' % loop.index }}'
                {% endfor -%}
            end || '-'
            || lpad(replace(split_part({{ label }}, ' ', 1), 'er', ''), 2, '0') as date
        )
    )
{%- endmacro %}


{# 2012-01-02 becomes 2012-02-01; null when the day is above 12. #}
{% macro swap_day_month(day_value) -%}
    try_cast(
        cast(extract(year from {{ day_value }}) as varchar) || '-'
        || lpad(cast(extract(day from {{ day_value }}) as varchar), 2, '0') || '-'
        || lpad(cast(extract(month from {{ day_value }}) as varchar), 2, '0') as date
    )
{%- endmacro %}
