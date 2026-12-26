select
    items.return_reason,
    products.category,
    count(*) as returns,
    sum(items.net_eur) as returned_eur,
    avg(items.days_to_return) as average_days,
    percentile_disc(0.5) within group (order by items.days_to_return) as median_days,
    (array_agg(items.order_item_id order by items.net_eur desc, items.order_item_id))[1] as most_expensive_item
from {{ ref('int_order_items_priced') }} as items
inner join {{ ref('dim_products') }} as products on items.product_id = products.product_id
where items.is_returned
group by items.return_reason, products.category
