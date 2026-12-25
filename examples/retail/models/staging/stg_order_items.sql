select
    id as order_item_id,
    order_id,
    product_id,
    quantity,
    cast(unit_price as numeric) as unit_price,
    coalesce(safe_cast(discount_percent as numeric), 0) as discount_percent
from {{ source('retail', 'raw_order_items') }}
