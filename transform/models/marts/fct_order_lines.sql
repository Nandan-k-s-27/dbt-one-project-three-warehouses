{{ config(
    materialized='incremental',
    incremental_strategy='merge',
    unique_key='order_line_id',
    on_schema_change='append_new_columns'
) }}

-- A cancelled line stays here with net_amount 0. `merge` never deletes, so filtering
-- cancelled lines out would leave the old revenue in place when an order is cancelled later.
with changed_lines as (
    select *
    from {{ ref('int_order_lines_priced') }}
    {{ incremental_filter('loaded_at', 'order_date') }}
)

select
    l.order_line_id,
    l.order_id,
    coalesce(c.customer_key, 'unknown') as customer_key,
    l.product_id,
    l.order_date,
    l.order_status,
    l.is_cancelled,
    l.currency_code,
    l.quantity,
    l.unit_price,
    l.discount_pct,
    l.gross_amount,
    l.net_amount,
    l.net_amount_inr,
    l.updated_at,
    l.loaded_at
from changed_lines as l
left join {{ ref('int_customers_versioned') }} as c
    on l.customer_id = c.customer_id
    and l.order_ts >= c.valid_from
    and (l.order_ts < c.valid_to or c.valid_to is null)
