select
    order_id,
    tag
from {{ ref('stg_orders') }}
cross join lateral unnest(string_to_array(tags, '|')) as t(tag)
where tag != ''
