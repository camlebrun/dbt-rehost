select
    items.order_item_id,
    items.order_id,
    items.product_id,
    items.quantity,
    round(items.quantity * items.unit_price * (1 - items.discount_percent / 100) * rates.rate_to_eur, 2) as net_eur,
    round(items.quantity * items.unit_price * rates.rate_to_eur, 2) as gross_eur,
    returns.order_item_id is not null as is_returned,
    returns.reason as return_reason,
    date_diff(returns.returned_on, orders.order_date, day) as days_to_return
from {{ ref('stg_order_items') }} as items
inner join {{ ref('stg_orders') }} as orders on items.order_id = orders.order_id
inner join {{ ref('int_order_rates') }} as rates on items.order_id = rates.order_id
left join {{ ref('stg_returns') }} as returns on items.order_item_id = returns.order_item_id
