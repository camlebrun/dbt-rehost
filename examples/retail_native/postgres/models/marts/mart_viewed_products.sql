-- The products inside the JSON of the events.
select
    item::bigint as product_id,
    count(*) as events,
    count(distinct events.customer_id) as customers
from {{ ref('stg_events') }} as events
cross join lateral json_array_elements_text(events.payload::json -> 'items') as items(item)
group by 1
