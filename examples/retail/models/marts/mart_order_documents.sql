-- One document per order, with its lines nested in it.
select
    orders.order_id,
    struct(orders.status as status, orders.currency as currency) as header,
    array_agg(struct(items.product_id, items.quantity) order by items.order_item_id) as lines,
    to_json_string(struct(orders.order_id as id, orders.status as status)) as document
from {{ ref('stg_orders') }} as orders
inner join {{ ref('stg_order_items') }} as items on orders.order_id = items.order_id
group by orders.order_id, orders.status, orders.currency
