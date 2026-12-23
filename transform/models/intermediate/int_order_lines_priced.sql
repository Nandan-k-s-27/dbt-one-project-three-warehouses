-- Billing rule: a missing or negative discount is 0, and 40 percent is the cap.
-- Left join on purpose: a line without an order header has to reach the tests, not vanish.
with joined as (
    select
        i.order_line_id,
        i.order_id,
        i.product_id,
        o.customer_id,
        o.order_ts,
        o.order_date,
        o.order_status,
        o.currency_code,
        o.rate_to_inr,
        o.is_cancelled,
        i.quantity,
        i.unit_price,
        cast(case
            when i.discount_pct is null or i.discount_pct < 0 then 0
            when i.discount_pct > 40 then 40
            else i.discount_pct
        end as decimal(5, 2)) as discount_pct,
        case when o.updated_at > i.updated_at then o.updated_at else i.updated_at end as updated_at,
        case when o.loaded_at > i.loaded_at then o.loaded_at else i.loaded_at end as loaded_at
    from {{ ref('stg_shop__order_items') }} as i
    left join {{ ref('int_orders_converted') }} as o
        on i.order_id = o.order_id
),

-- Multiply by 0.01 instead of dividing by 100: DuckDB turns a decimal division into a
-- double, and the other engines keep different scales.
priced as (
    select
        *,
        cast(quantity * unit_price as decimal(18, 2)) as gross_amount,
        cast(case
            when is_cancelled = {{ bool_literal(true) }} then 0
            else quantity * unit_price * (100 - discount_pct) * 0.01
        end as decimal(18, 2)) as net_amount
    from joined
)

select
    order_line_id,
    order_id,
    product_id,
    customer_id,
    order_ts,
    order_date,
    order_status,
    is_cancelled,
    currency_code,
    quantity,
    unit_price,
    discount_pct,
    gross_amount,
    net_amount,
    cast(net_amount * rate_to_inr as decimal(18, 2)) as net_amount_inr,
    updated_at,
    loaded_at
from priced
