select
    device_os,
    count(distinct customer_id) as visitors,
    count(distinct customer_id) filter (where step = 'cart') as with_cart,
    count(distinct case when step = 'purchase' then customer_id end) as buyers,
    round((count(*) filter (where step = 'purchase'))::numeric / nullif(count(*) filter (where step = 'view'), 0), 4)
        as purchases_per_view,
    min(date_trunc('day', occurred_at)) as first_day,
    max(extract(epoch from occurred_at))::bigint as last_epoch
from {{ ref('stg_events') }}
group by device_os
