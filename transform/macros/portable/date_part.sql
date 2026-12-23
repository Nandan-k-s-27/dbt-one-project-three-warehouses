{# year, quarter, month or day as an integer. T-SQL has datepart() and no extract(). #}
{% macro date_part(part, expression) -%}
    {{ return(adapter.dispatch('date_part', 'shop')(part, expression)) }}
{%- endmacro %}

{% macro default__date_part(part, expression) -%}
    cast(extract({{ part }} from {{ expression }}) as integer)
{%- endmacro %}

{% macro fabric__date_part(part, expression) -%}
    datepart({{ part }}, {{ expression }})
{%- endmacro %}
