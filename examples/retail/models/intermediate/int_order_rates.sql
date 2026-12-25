-- The last rate known on the day of the order.
select
    orders.order_id,
    orders.currency,
    if(orders.currency = 'EUR', 1, rates.rate_to_eur) as rate_to_eur
from {{ ref('stg_orders') }} as orders
left join {{ ref('stg_exchange_rates') }} as rates
    on orders.currency = rates.currency and rates.valid_from <= orders.order_date
qualify row_number() over (partition by orders.order_id order by rates.valid_from desc) = 1
