{# First digit of the INSEE legal category. #}
{% macro legal_form(legal_category) -%}
    case
        when left({{ legal_category }}, 1) = '1' then 'sole_trader'
        when left({{ legal_category }}, 1) in ('5', '6') then 'company'
        else 'other'
    end
{%- endmacro %}
