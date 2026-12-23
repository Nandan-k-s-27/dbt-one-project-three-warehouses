-- Numbers from a cross join of digits: every engine runs it, and it needs no recursive CTE.
with digits as (
    {% for digit in range(10) -%}
    select {{ digit }} as d{{ ' union all' if not loop.last }}
    {% endfor %}
),

numbers as (
    select ones.d + 10 * tens.d + 100 * hundreds.d + 1000 * thousands.d as n
    from digits as ones
    cross join digits as tens
    cross join digits as hundreds
    cross join digits as thousands
),

days as (
    select cast({{ dbt.dateadd('day', 'n', "cast('" ~ var('date_spine_start') ~ "' as date)") }} as date) as date_day
    from numbers
    where n < {{ var('date_spine_days') }}
),

numbered as (
    select
        date_day,
        -- 1 January 1900 was a Monday. Built-in weekday numbers differ on every engine.
        {{ dbt.datediff("cast('1900-01-01' as date)", 'date_day', 'day') }} % 7 + 1 as iso_day_of_week
    from days
)

select
    date_day,
    {{ date_part('year', 'date_day') }} as year_number,
    {{ date_part('quarter', 'date_day') }} as quarter_number,
    {{ date_part('month', 'date_day') }} as month_number,
    cast({{ dbt.date_trunc('month', 'date_day') }} as date) as month_start,
    cast(iso_day_of_week as integer) as iso_day_of_week,
    case when iso_day_of_week >= 6 then {{ bool_literal(true) }} else {{ bool_literal(false) }} end as is_weekend
from numbered
