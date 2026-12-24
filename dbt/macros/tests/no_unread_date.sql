{# A date written in the source must be readable. #}
{% test no_unread_date(model, date_column, flag_column) %}
select *
from {{ model }}
where {{ flag_column }} and {{ date_column }} is null
{% endtest %}
