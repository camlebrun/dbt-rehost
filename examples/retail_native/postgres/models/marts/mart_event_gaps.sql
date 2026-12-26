-- The campaigns that each customer had clicked on, event after event.
select
    id as event_id,
    customer_id,
    count(*) filter (where url like '%utm_source%')
        over (partition by customer_id order by occurred_at::timestamp, id rows unbounded preceding) as campaigns_so_far
from {{ source('retail', 'raw_events') }}
