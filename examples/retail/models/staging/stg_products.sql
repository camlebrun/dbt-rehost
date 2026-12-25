select
    id as product_id,
    sku,
    left(sku, 1) as sku_family,
    safe_cast(substr(sku, 2, 3) as int64) as sku_number,
    title,
    split(category_path, ' > ')[offset(0)] as category,
    cast(price as numeric) as list_price,
    json_value(attributes, '$.color') as color,
    safe_cast(json_value(attributes, '$.weight_g') as int64) as weight_g,
    json_value(attributes, '$.maker.country') as made_in,
    cast(is_active as bool) as is_active
from {{ source('retail', 'raw_products') }}
