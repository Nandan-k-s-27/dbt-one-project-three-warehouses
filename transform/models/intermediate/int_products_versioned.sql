select
    product_id,
    trim(product_name) as product_name,
    trim(category) as category,
    cast(unit_price as decimal(18, 2)) as unit_price,
    row_number() over (
        partition by product_id
        order by dbt_valid_from
    ) as version_number,
    lag(cast(unit_price as decimal(18, 2))) over (
        partition by product_id
        order by dbt_valid_from
    ) as previous_unit_price,
    case when dbt_valid_to is null then {{ bool_literal(true) }} else {{ bool_literal(false) }} end as is_current,
    case when dbt_is_deleted = 'True' then {{ bool_literal(true) }} else {{ bool_literal(false) }} end as is_deleted
from {{ ref('snap_products') }}
