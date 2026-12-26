-- One document per order, with its lines nested in it.
select
    orders.order_id,
    json_build_object('status', orders.status, 'currency', orders.currency) as header,
    json_agg(json_build_object('product_id', items.product_id, 'quantity', items.quantity) order by items.order_item_id) as lines,
    row_to_json((select d from (select orders.order_id as id, orders.status as status) as d))::text as document
from {{ ref('stg_orders') }} as orders
inner join {{ ref('stg_order_items') }} as items on orders.order_id = items.order_id
group by orders.order_id, orders.status, orders.currency
