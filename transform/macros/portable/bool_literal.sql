{# T-SQL has no boolean type or true/false keywords: it stores 1 and 0 in a `bit`.
   Always compare (`where is_current = {{ bool_literal(true) }}`), never `where is_current`. #}
{% macro bool_literal(value) -%}
    {{ return(adapter.dispatch('bool_literal', 'shop')(value)) }}
{%- endmacro %}

{% macro default__bool_literal(value) -%}
    {{ 'true' if value else 'false' }}
{%- endmacro %}

{% macro fabric__bool_literal(value) -%}
    cast({{ 1 if value else 0 }} as bit)
{%- endmacro %}
