select
    cast(product_id as integer) as product_id,
    trim(product_name) as product_name,
    trim(category) as category,
    cast(unit_price as decimal(18, 2)) as unit_price,
    cast(created_at as {{ dbt.type_timestamp() }}) as created_at,
    cast(updated_at as {{ dbt.type_timestamp() }}) as updated_at,
    cast(loaded_at as {{ dbt.type_timestamp() }}) as loaded_at
from {{ source('shop', 'products') }}
