-- Revenue in the mart equals what the shop billed, per day and currency. The billed total
-- comes from the order header, which no model uses to calculate revenue.
-- Full join: an inner join would hide a day that is missing from one side.
with raw_side as (
    select
        cast(order_ts as date) as order_date,
        upper(trim(currency)) as currency_code,
        sum(amount) as amount
    from {{ source('shop', 'orders') }}
    where upper(trim(status)) <> 'CANCELLED'
    group by cast(order_ts as date), upper(trim(currency))
),

mart_side as (
    select
        order_date,
        currency_code,
        sum(net_amount) as amount
    from {{ ref('fct_order_lines') }}
    group by order_date, currency_code
)

select
    coalesce(r.order_date, m.order_date) as order_date,
    coalesce(r.currency_code, m.currency_code) as currency_code,
    r.amount as raw_amount,
    m.amount as mart_amount
from raw_side as r
full outer join mart_side as m
    on r.order_date = m.order_date
    and r.currency_code = m.currency_code
where abs(coalesce(r.amount, 0) - coalesce(m.amount, 0)) > 0.01
