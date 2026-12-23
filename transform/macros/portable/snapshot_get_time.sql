{# The time a snapshot writes when a row disappears from the source. Source timestamps are
   UTC, so this must be too. The built-in DuckDB version uses the machine's local time, and
   dbt v2.0.20 ignores `settings: {TimeZone: UTC}` in the profile. The Snowflake, Databricks
   and Fabric versions are left as they ship. #}
{% macro duckdb__snapshot_get_time() -%}
    cast(now() at time zone 'utc' as timestamp)
{%- endmacro %}
