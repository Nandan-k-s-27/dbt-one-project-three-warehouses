-- The feed is append-only and delivers at least once: keep the newest version of each payment.
with ranked as (
    select
        payment_id,
        order_id,
        payment_ts,
        method,
        kind,
        status,
        amount,
        updated_at,
        loaded_at,
        row_number() over (
            partition by payment_id
            order by updated_at desc, loaded_at desc
        ) as version_rank
    from {{ source('shop', 'payments') }}
)

select
    cast(payment_id as integer) as payment_id,
    cast(order_id as integer) as order_id,
    cast(payment_ts as {{ dbt.type_timestamp() }}) as payment_ts,
    upper(trim(method)) as payment_method,
    upper(trim(kind)) as payment_kind,
    upper(trim(status)) as payment_status,
    cast(amount as decimal(18, 2)) as amount,
    cast(updated_at as {{ dbt.type_timestamp() }}) as updated_at,
    cast(loaded_at as {{ dbt.type_timestamp() }}) as loaded_at
from ranked
where version_rank = 1
