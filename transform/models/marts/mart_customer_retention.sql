with months as (
    {% for month in range(var('retention_months') + 1) -%}
    select {{ month }} as months_since_first{{ ' union all' if not loop.last }}
    {% endfor %}
),

cohorts as (
    select
        cohort_month,
        count(distinct customer_id) as cohort_size
    from {{ ref('int_customer_orders_sequenced') }}
    group by cohort_month
),

latest as (
    select max(order_month) as latest_month
    from {{ ref('int_customer_orders_sequenced') }}
),

-- Every month a cohort has lived through gets a row, so a month with nobody active reads 0.
grid as (
    select
        c.cohort_month,
        c.cohort_size,
        m.months_since_first
    from cohorts as c
    cross join months as m
    cross join latest as l
    where {{ dbt.datediff('c.cohort_month', 'l.latest_month', 'month') }} >= m.months_since_first
),

activity as (
    select
        cohort_month,
        months_since_first,
        count(distinct customer_id) as active_customers
    from {{ ref('int_customer_orders_sequenced') }}
    group by cohort_month, months_since_first
)

select
    g.cohort_month,
    cast(g.months_since_first as integer) as months_since_first,
    cast(g.cohort_size as integer) as cohort_size,
    cast(coalesce(a.active_customers, 0) as integer) as active_customers,
    cast(
        cast(coalesce(a.active_customers, 0) as decimal(18, 6)) / g.cohort_size as decimal(9, 4)
    ) as retention_rate
from grid as g
left join activity as a
    on g.cohort_month = a.cohort_month
    and g.months_since_first = a.months_since_first
