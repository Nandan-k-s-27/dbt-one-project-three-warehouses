{# One line per target. Run it on two warehouses and compare: the lines must be equal. #}
{% macro print_totals() %}
    {% set query %}
        select
            count(*) as line_count,
            count(distinct order_id) as order_count,
            cast(sum(net_amount_inr) as decimal(18, 2)) as net_revenue_inr
        from {{ ref('fct_order_lines') }}
    {% endset %}
    {% if execute %}
        {% set row = run_query(query).rows[0] %}
        {{ log('TOTALS lines=' ~ row[0] ~ ' orders=' ~ row[1] ~ ' net_revenue_inr=' ~ row[2], info=true) }}
    {% endif %}
{% endmacro %}
