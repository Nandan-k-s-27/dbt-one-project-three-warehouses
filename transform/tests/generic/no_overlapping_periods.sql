{# Two versions of one key never cover the same moment, and no period ends before it starts. #}
{% test no_overlapping_periods(model, unique_key) %}
select
    a.{{ unique_key }},
    a.dbt_valid_from,
    a.dbt_valid_to,
    b.dbt_valid_from as other_valid_from
from {{ model }} as a
inner join {{ model }} as b
    on a.{{ unique_key }} = b.{{ unique_key }}
    and a.dbt_scd_id <> b.dbt_scd_id
    and a.dbt_valid_from <= b.dbt_valid_from
    and (a.dbt_valid_to is null or a.dbt_valid_to > b.dbt_valid_from)
union all
select
    {{ unique_key }},
    dbt_valid_from,
    dbt_valid_to,
    dbt_valid_from as other_valid_from
from {{ model }}
where dbt_valid_to < dbt_valid_from
{% endtest %}
