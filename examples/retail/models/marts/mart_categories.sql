-- The path of each category, cut in pieces.
select
    id as product_id,
    array_length(split(category_path, ' > ')) as depth,
    array_reverse(split(category_path, ' > '))[offset(0)] as leaf_category
from {{ source('retail', 'raw_products') }}
