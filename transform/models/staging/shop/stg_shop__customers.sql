select
    cast(customer_id as integer) as customer_id,
    trim(full_name) as full_name,
    lower(trim(email)) as email,
    coalesce(nullif(trim(city), ''), 'Unknown') as city,
    upper(trim(segment)) as segment,
    cast(created_at as {{ dbt.type_timestamp() }}) as created_at,
    cast(updated_at as {{ dbt.type_timestamp() }}) as updated_at,
    cast(loaded_at as {{ dbt.type_timestamp() }}) as loaded_at
from {{ source('shop', 'customers') }}
