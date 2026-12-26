select
    id as order_item_id,
    order_id,
    product_id,
    quantity,
    unit_price::numeric as unit_price,
    coalesce(case when discount_percent::text ~ '^-?[0-9]+(\.[0-9]+)?$' then discount_percent::numeric end, 0) as discount_percent
from {{ source('retail', 'raw_order_items') }}
