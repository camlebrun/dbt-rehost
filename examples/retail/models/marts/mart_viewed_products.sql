-- The products inside the JSON of the events.
select
    cast(item as int64) as product_id,
    count(*) as events,
    count(distinct events.customer_id) as customers
from {{ ref('stg_events') }} as events
cross join unnest(json_value_array(events.payload, '$.items')) as item
group by 1
