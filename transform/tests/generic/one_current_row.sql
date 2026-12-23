{# Every key has exactly one open version. Zero is as wrong as two. #}
{% test one_current_row(model, unique_key) %}
select
    {{ unique_key }},
    sum(case when dbt_valid_to is null then 1 else 0 end) as open_versions
from {{ model }}
group by {{ unique_key }}
having sum(case when dbt_valid_to is null then 1 else 0 end) <> 1
{% endtest %}
