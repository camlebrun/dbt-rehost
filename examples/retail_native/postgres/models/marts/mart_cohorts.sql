select
    date_trunc('quarter', first_order_date)::date as cohort,
    ((extract(year from order_date) - extract(year from first_order_date)) * 12
        + extract(month from order_date) - extract(month from first_order_date))::bigint as months_later,
    count(distinct customer_id) as customers,
    count(*) as orders
from {{ ref('int_customer_orders') }}
group by 1, 2
