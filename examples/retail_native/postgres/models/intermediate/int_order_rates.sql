-- The last rate known on the day of the order.
select distinct on (orders.order_id)
    orders.order_id,
    orders.currency,
    case when orders.currency = 'EUR' then 1 else rates.rate_to_eur end as rate_to_eur
from {{ ref('stg_orders') }} as orders
left join {{ ref('stg_exchange_rates') }} as rates
    on orders.currency = rates.currency and rates.valid_from <= orders.order_date
order by orders.order_id, rates.valid_from desc
