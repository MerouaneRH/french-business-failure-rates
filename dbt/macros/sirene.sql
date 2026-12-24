{# First digit of the INSEE legal category. #}
{% macro legal_form(legal_category) -%}
    case
        when left({{ legal_category }}, 1) = '1' then 'sole_trader'
        when left({{ legal_category }}, 1) = '5' then 'commercial_company'
        when left({{ legal_category }}, 1) = '6' then 'other_registered'
        else 'other'
    end
{%- endmacro %}
