select
    order_id,
    product,
    ifnull(safe_cast(quantity as int64), 0) as quantity,
    {{ cents_to_euros('unit_price_cents') }} as unit_price
from {{ ref('raw_order_items') }}
