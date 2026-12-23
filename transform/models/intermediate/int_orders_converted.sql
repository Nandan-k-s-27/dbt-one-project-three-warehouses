select
    o.order_id,
    o.customer_id,
    o.order_ts,
    o.order_date,
    o.order_status,
    o.currency_code,
    o.billed_amount,
    r.rate_to_inr,
    o.updated_at,
    o.loaded_at,
    case
        when o.order_status = 'CANCELLED' then {{ bool_literal(true) }}
        else {{ bool_literal(false) }}
    end as is_cancelled
from {{ ref('stg_shop__orders') }} as o
left join {{ ref('exchange_rates') }} as r
    on o.currency_code = r.currency_code
