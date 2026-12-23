-- The feed is append-only and delivers at least once: keep the newest version of each line.
with ranked as (
    select
        order_line_id,
        order_id,
        product_id,
        quantity,
        unit_price,
        discount_pct,
        updated_at,
        loaded_at,
        row_number() over (
            partition by order_line_id
            order by updated_at desc, loaded_at desc
        ) as version_rank
    from {{ source('shop', 'order_items') }}
)

select
    cast(order_line_id as integer) as order_line_id,
    cast(order_id as integer) as order_id,
    cast(product_id as integer) as product_id,
    cast(quantity as integer) as quantity,
    cast(unit_price as decimal(18, 2)) as unit_price,
    cast(discount_pct as decimal(5, 2)) as discount_pct,
    cast(updated_at as {{ dbt.type_timestamp() }}) as updated_at,
    cast(loaded_at as {{ dbt.type_timestamp() }}) as loaded_at
from ranked
where version_rank = 1
