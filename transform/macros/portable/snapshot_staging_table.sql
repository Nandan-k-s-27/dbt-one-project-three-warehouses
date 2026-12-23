{# dbt-fabric 1.12.0 ships an incomplete version of this macro. The closing row of a deleted
   record gets the id of the row it closes, so the merge never inserts it, and a record that
   returns later is not handled at all. dbt's own version does both and is valid T-SQL. #}
{% macro fabric__snapshot_staging_table(strategy, temp_snapshot_relation, target_relation) -%}
    {{ dbt.default__snapshot_staging_table(strategy, 'select * from ' ~ temp_snapshot_relation, target_relation) }}
{%- endmacro %}
