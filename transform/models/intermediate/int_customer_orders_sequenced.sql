-- A cancelled order is not activity, so it neither starts a cohort nor keeps a customer active.
with kept as (
    select
        order_id,
        customer_id,
        cast({{ dbt.date_trunc('month', 'order_date') }} as date) as order_month
    from {{ ref('int_orders_converted') }}
    where is_cancelled = {{ bool_literal(false) }}
),

sequenced as (
    select
        order_id,
        customer_id,
        order_month,
        min(order_month) over (partition by customer_id) as cohort_month
    from kept
)

select
    order_id,
    customer_id,
    order_month,
    cohort_month,
    {{ dbt.datediff('cohort_month', 'order_month', 'month') }} as months_since_first
from sequenced
