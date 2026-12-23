select
    order_id,
    sum(settled_amount) as net_settled
from {{ ref('fct_payments') }}
group by order_id
having sum(settled_amount) < 0
