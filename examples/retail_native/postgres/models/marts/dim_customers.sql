select
    customers.customer_id,
    customers.customer_name,
    customers.email_domain,
    customers.has_valid_email,
    coalesce(customers.country_code, 'XX') as country_code,
    customers.birth_date,
    (2024 - extract(year from customers.birth_date))::bigint as age_in_2024,
    (extract(year from customers.birth_date)::int / 10 * 10)::text || 's' as birth_decade,
    customers.created_at,
    (customers.created_at at time zone 'UTC' at time zone 'Europe/Paris')::date as created_on_in_paris,
    customers.preferred_channel,
    customers.wants_newsletter,
    count(orders.order_id) as orders,
    min(orders.order_date) as first_order_date,
    max(orders.order_date) as last_order_date
from {{ ref('stg_customers') }} as customers
left join {{ ref('int_customer_orders') }} as orders on customers.customer_id = orders.customer_id
group by 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12
