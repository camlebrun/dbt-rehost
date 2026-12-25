select orders.order_id
from {{ ref('fct_orders') }} as orders
inner join {{ ref('int_order_items_priced') }} as items on orders.order_id = items.order_id
group by orders.order_id
having abs(sum(items.net_eur) - max(orders.net_eur)) > 0.01
