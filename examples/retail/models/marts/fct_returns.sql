select
    items.return_reason,
    products.category,
    count(*) as returns,
    sum(items.net_eur) as returned_eur,
    avg(items.days_to_return) as average_days,
    approx_quantiles(items.days_to_return, 2)[offset(1)] as median_days,
    array_agg(items.order_item_id order by items.net_eur desc, items.order_item_id limit 1)[offset(0)] as most_expensive_item
from {{ ref('int_order_items_priced') }} as items
inner join {{ ref('dim_products') }} as products on items.product_id = products.product_id
where items.is_returned
group by items.return_reason, products.category
