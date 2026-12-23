-- An incremental run converts only recent rows. After a rate change the older ones keep the
-- old rate until a full refresh, and revenue would mix the two.
with converted as (
    select
        'order line' as row_type,
        order_line_id as row_id,
        currency_code,
        net_amount as amount,
        net_amount_inr as amount_inr
    from {{ ref('fct_order_lines') }}
    union all
    select
        'payment' as row_type,
        payment_id as row_id,
        currency_code,
        settled_amount as amount,
        settled_amount_inr as amount_inr
    from {{ ref('fct_payments') }}
)

select
    c.row_type,
    c.row_id,
    c.amount,
    c.amount_inr,
    r.rate_to_inr
from converted as c
left join {{ ref('exchange_rates') }} as r
    on c.currency_code = r.currency_code
where c.amount_inr is null
    or r.rate_to_inr is null
    or c.amount_inr <> cast(c.amount * r.rate_to_inr as decimal(18, 2))
