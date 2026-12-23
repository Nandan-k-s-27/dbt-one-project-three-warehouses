select
    order_date,
    cast(count(distinct case when is_cancelled = {{ bool_literal(false) }} then order_id end) as integer) as orders,
    cast(count(distinct case when is_cancelled = {{ bool_literal(true) }} then order_id end) as integer) as cancelled_orders,
    cast(sum(case when is_cancelled = {{ bool_literal(false) }} then quantity else 0 end) as integer) as units,
    cast(sum(net_amount_inr) as decimal(18, 2)) as net_revenue_inr
from {{ ref('fct_order_lines') }}
group by order_date
