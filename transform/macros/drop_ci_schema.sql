{# Drops a pull request schema and the suffixed schemas dbt made next to it.
   Refuses any name that does not start with `ci_`. #}
{% macro drop_ci_schema(schema) %}
    {% if not schema.startswith('ci_') %}
        {{ exceptions.raise_compiler_error("Refusing to drop '" ~ schema ~ "': only ci_ schemas are throwaway.") }}
    {% endif %}
    {% for suffix in ['', '_reference', '_snapshots', '_test_failures'] %}
        {% do adapter.drop_schema(api.Relation.create(database=target.database, schema=schema ~ suffix)) %}
        {{ log('Dropped ' ~ schema ~ suffix, info=true) }}
    {% endfor %}
{% endmacro %}
