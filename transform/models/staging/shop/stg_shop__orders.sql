select
    cast(order_id as integer) as order_id,
    cast(customer_id as integer) as customer_id,
    cast(order_ts as {{ dbt.type_timestamp() }}) as order_ts,
    cast(order_ts as date) as order_date,
    upper(trim(status)) as order_status,
    upper(trim(currency)) as currency_code,
    cast(amount as decimal(18, 2)) as billed_amount,
    cast(updated_at as {{ dbt.type_timestamp() }}) as updated_at,
    cast(loaded_at as {{ dbt.type_timestamp() }}) as loaded_at
from {{ source('shop', 'orders') }}
