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
