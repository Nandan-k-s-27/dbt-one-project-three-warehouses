-- Only settled money counts. A refund is negative.
with joined as (
    select
        p.payment_id,
        p.order_id,
        o.customer_id,
        o.order_date,
        p.payment_ts,
        cast(p.payment_ts as date) as payment_date,
        p.payment_method,
        p.payment_kind,
        p.payment_status,
        o.currency_code,
        o.rate_to_inr,
        p.amount,
        p.updated_at,
        case when o.loaded_at > p.loaded_at then o.loaded_at else p.loaded_at end as loaded_at,
        cast(case
            when p.payment_status <> 'SETTLED' then 0
            when p.payment_kind = 'REFUND' then -1 * p.amount
            else p.amount
        end as decimal(18, 2)) as settled_amount
    from {{ ref('stg_shop__payments') }} as p
    left join {{ ref('int_orders_converted') }} as o
        on p.order_id = o.order_id
)

select
    payment_id,
    order_id,
    customer_id,
    payment_ts,
    payment_date,
    payment_method,
    payment_kind,
    payment_status,
    currency_code,
    amount,
    settled_amount,
    cast(settled_amount * rate_to_inr as decimal(18, 2)) as settled_amount_inr,
    case
        when payment_kind = 'SALE' and payment_status = 'SETTLED'
            and {{ dbt.datediff('order_date', 'payment_date', 'day') }} > {{ var('late_payment_days') }}
            then {{ bool_literal(true) }}
        else {{ bool_literal(false) }}
    end as is_late,
    updated_at,
    loaded_at
from joined
