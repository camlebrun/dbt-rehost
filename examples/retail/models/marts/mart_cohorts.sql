select
    date_trunc(first_order_date, quarter) as cohort,
    date_diff(order_date, first_order_date, month) as months_later,
    count(distinct customer_id) as customers,
    count(*) as orders
from {{ ref('int_customer_orders') }}
group by 1, 2
