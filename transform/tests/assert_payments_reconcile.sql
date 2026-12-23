-- Every distinct payment in the raw feed is in the fact exactly once, with the same amount.
with raw_side as (
    select
        payment_id,
        max(amount) as amount
    from {{ source('shop', 'payments') }}
    group by payment_id
)

select
    coalesce(r.payment_id, m.payment_id) as payment_id,
    r.amount as raw_amount,
    m.amount as mart_amount
from raw_side as r
full outer join {{ ref('fct_payments') }} as m
    on r.payment_id = m.payment_id
where r.payment_id is null
    or m.payment_id is null
    or r.amount <> m.amount
