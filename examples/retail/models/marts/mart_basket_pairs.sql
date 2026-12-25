select
    least(a.product_id, b.product_id) as first_product_id,
    greatest(a.product_id, b.product_id) as second_product_id,
    count(distinct a.order_id) as orders
from {{ ref('stg_order_items') }} as a
inner join {{ ref('stg_order_items') }} as b on a.order_id = b.order_id and a.product_id < b.product_id
group by 1, 2
having count(distinct a.order_id) > 1
