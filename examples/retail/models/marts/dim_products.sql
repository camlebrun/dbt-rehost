select
    product_id,
    sku,
    sku_family,
    sku_number,
    title,
    category,
    list_price,
    case when list_price < 30 then 'low' when list_price < 100 then 'middle' else 'high' end as price_band,
    coalesce(color, 'unknown') as color,
    round(weight_g / 1000, 3) as weight_kg,
    made_in,
    is_active,
    lpad(cast(product_id as string), 6, '0') as product_code
from {{ ref('stg_products') }}
