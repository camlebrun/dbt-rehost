-- The path of each category, cut in pieces.
select
    id as product_id,
    cardinality(string_to_array(category_path, ' > ')) as depth,
    split_part(category_path, ' > ', -1) as leaf_category
from {{ source('retail', 'raw_products') }}
