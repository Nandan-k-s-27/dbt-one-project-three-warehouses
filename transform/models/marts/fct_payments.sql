{{ config(
    materialized='incremental',
    incremental_strategy='merge',
    unique_key='payment_id',
    on_schema_change='append_new_columns'
) }}

with changed_payments as (
    select *
    from {{ ref('int_payments_classified') }}
    {{ incremental_filter('loaded_at', 'payment_date') }}
)

select
    p.payment_id,
    p.order_id,
    coalesce(c.customer_key, 'unknown') as customer_key,
    p.payment_date,
    p.payment_method,
    p.payment_kind,
    p.payment_status,
    p.is_late,
    p.currency_code,
    p.amount,
    p.settled_amount,
    p.settled_amount_inr,
    p.updated_at,
    p.loaded_at
from changed_payments as p
left join {{ ref('int_customers_versioned') }} as c
    on p.customer_id = c.customer_id
    and p.payment_ts >= c.valid_from
    and (p.payment_ts < c.valid_to or c.valid_to is null)
