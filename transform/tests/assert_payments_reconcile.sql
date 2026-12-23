-- Every distinct payment in the raw feed is in the fact exactly once, as its newest version.
with ranked as (
    select
        payment_id,
        amount,
        upper(trim(status)) as payment_status,
        row_number() over (
            partition by payment_id
            order by updated_at desc, loaded_at desc
        ) as version_rank
    from {{ source('shop', 'payments') }}
),

raw_side as (
    select
        payment_id,
        amount,
        payment_status
    from ranked
    where version_rank = 1
)

select
    coalesce(r.payment_id, m.payment_id) as payment_id,
    r.amount as raw_amount,
    m.amount as mart_amount,
    r.payment_status as raw_status,
    m.payment_status as mart_status
from raw_side as r
full outer join {{ ref('fct_payments') }} as m
    on r.payment_id = m.payment_id
where r.payment_id is null
    or m.payment_id is null
    or r.amount <> m.amount
    or r.payment_status <> m.payment_status
