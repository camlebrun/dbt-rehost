select
    order_id,
    customer_id,
    ordered_at,
    order_date,
    row_number() over (partition by customer_id order by ordered_at, order_id) as order_number,
    lag(order_date) over (partition by customer_id order by ordered_at, order_id) as previous_order_date,
    first_value(order_date) over (partition by customer_id order by ordered_at, order_id) as first_order_date
from {{ ref('stg_orders') }}
where status not in ('cancelled')
