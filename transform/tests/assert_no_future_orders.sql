-- Compared with the row's own load time, so the result does not depend on a session time zone.
select
    order_id,
    order_ts,
    loaded_at
from {{ ref('stg_shop__orders') }}
where order_ts > loaded_at
