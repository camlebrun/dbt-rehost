select
    id as product_id,
    sku,
    left(sku, 1) as sku_family,
    case when substr(sku, 2, 3) ~ '^[0-9]+$' then substr(sku, 2, 3)::bigint end as sku_number,
    title,
    split_part(category_path, ' > ', 1) as category,
    price::numeric as list_price,
    attributes::json ->> 'color' as color,
    case when attributes::json ->> 'weight_g' ~ '^-?[0-9]+$' then (attributes::json ->> 'weight_g')::bigint end as weight_g,
    attributes::json #>> '{maker,country}' as made_in,
    is_active::boolean as is_active
from {{ source('retail', 'raw_products') }}
