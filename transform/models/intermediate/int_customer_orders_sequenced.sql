-- A cancelled order is not activity, so it neither starts a cohort nor keeps a customer active.
with kept as (
    select
        order_id,
        customer_id,
        order_ts,
        cast({{ dbt.date_trunc('month', 'order_date') }} as date) as order_month
    from {{ ref('int_orders_converted') }}
    where is_cancelled = {{ bool_literal(false) }}
),

sequenced as (
    select
        order_id,
        customer_id,
        order_month,
        row_number() over (partition by customer_id order by order_ts, order_id) as order_number,
        min(order_month) over (partition by customer_id) as cohort_month
    from kept
)

select
    order_id,
    customer_id,
    order_month,
    order_number,
    cohort_month,
    {{ dbt.datediff('cohort_month', 'order_month', 'month') }} as months_since_first
from sequenced
