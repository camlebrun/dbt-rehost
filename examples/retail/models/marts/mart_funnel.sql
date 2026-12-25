select
    device_os,
    count(distinct customer_id) as visitors,
    count(distinct if(step = 'cart', customer_id, null)) as with_cart,
    count(distinct case when step = 'purchase' then customer_id end) as buyers,
    round(safe_divide(countif(step = 'purchase'), countif(step = 'view')), 4) as purchases_per_view,
    min(timestamp_trunc(occurred_at, day)) as first_day,
    max(unix_seconds(occurred_at)) as last_epoch
from {{ ref('stg_events') }}
group by device_os
