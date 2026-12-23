select
    customer_key,
    customer_id,
    cast(version_number as integer) as version_number,
    full_name,
    email,
    city,
    segment,
    valid_from,
    valid_to,
    is_current,
    is_deleted
from {{ ref('int_customers_versioned') }}
union all
-- For orders of a customer who was deleted before the first snapshot could see them.
select
    'unknown' as customer_key,
    -1 as customer_id,
    1 as version_number,
    'Unknown' as full_name,
    'Unknown' as email,
    'Unknown' as city,
    'UNKNOWN' as segment,
    cast('1900-01-01' as {{ dbt.type_timestamp() }}) as valid_from,
    cast(null as {{ dbt.type_timestamp() }}) as valid_to,
    {{ bool_literal(true) }} as is_current,
    {{ bool_literal(false) }} as is_deleted
