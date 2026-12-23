with versions as (
    select
        customer_id,
        full_name,
        email,
        city,
        segment,
        created_at,
        dbt_scd_id,
        dbt_valid_from,
        dbt_valid_to,
        dbt_is_deleted,
        row_number() over (
            partition by customer_id
            order by dbt_valid_from
        ) as version_number
    from {{ ref('snap_customers') }}
),

-- The snapshot cannot know what came before its first run, so the first version covers
-- all earlier time. Without this, old orders would match no customer.
backdated as (
    select
        *,
        case
            when version_number = 1 then cast('1900-01-01' as {{ dbt.type_timestamp() }})
            else cast(dbt_valid_from as {{ dbt.type_timestamp() }})
        end as valid_from
    from versions
)

select
    dbt_scd_id as customer_key,
    customer_id,
    version_number,
    trim(full_name) as full_name,
    lower(trim(email)) as email,
    coalesce(nullif(trim(city), ''), 'Unknown') as city,
    upper(trim(segment)) as segment,
    cast(created_at as {{ dbt.type_timestamp() }}) as created_at,
    valid_from,
    cast(dbt_valid_to as {{ dbt.type_timestamp() }}) as valid_to,
    case when valid_from < dbt_valid_from then {{ bool_literal(true) }} else {{ bool_literal(false) }} end as is_backdated,
    case when dbt_valid_to is null then {{ bool_literal(true) }} else {{ bool_literal(false) }} end as is_current,
    case when dbt_is_deleted = 'True' then {{ bool_literal(true) }} else {{ bool_literal(false) }} end as is_deleted
from backdated
