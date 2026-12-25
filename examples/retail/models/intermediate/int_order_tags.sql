select
    order_id,
    tag
from {{ ref('stg_orders') }}
cross join unnest(split(tags, '|')) as tag
where tag != ''
