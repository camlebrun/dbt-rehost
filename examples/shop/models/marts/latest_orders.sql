select
    customer_id,
    order_id,
    concat(cast(customer_id as string), "-", cast(order_id as string)) as order_key,
    date_add(order_date, interval 14 day) as return_deadline
from {{ ref('fct_orders') }}
where status = 'paid'
qualify row_number() over (partition by customer_id order by order_date desc) = 1
