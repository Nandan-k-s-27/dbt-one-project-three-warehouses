-- A warning, because the revenue is right. It means a customer was deleted before the first
-- snapshot, or orders were loaded before their customers.
{{ config(severity='warn') }}

select
    order_line_id,
    order_id
from {{ ref('fct_order_lines') }}
where customer_key = 'unknown'
