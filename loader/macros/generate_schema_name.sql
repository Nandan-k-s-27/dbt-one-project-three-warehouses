{# Raw tables always land in `raw`, whatever schema the profile names. #}
{% macro generate_schema_name(custom_schema_name, node) -%}
    raw
{%- endmacro %}
