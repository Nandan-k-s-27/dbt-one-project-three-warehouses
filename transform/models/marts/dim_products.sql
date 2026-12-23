select
    product_id,
    product_name,
    category,
    unit_price,
    previous_unit_price,
    cast(version_number - 1 as integer) as times_changed,
    is_deleted
from {{ ref('int_products_versioned') }}
where is_current = {{ bool_literal(true) }}
