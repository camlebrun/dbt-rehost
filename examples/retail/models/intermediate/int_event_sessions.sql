-- A session ends after a day without an event.
with steps as (
    select
        event_id, customer_id, occurred_at, step, device_os, utm_source,
        timestamp_diff(
            occurred_at, lag(occurred_at) over (partition by customer_id order by occurred_at, event_id), hour
        ) as hours_since_last
    from {{ ref('stg_events') }}
),

numbered as (
    select
        *,
        sum(if(hours_since_last is null or hours_since_last >= 24, 1, 0))
            over (partition by customer_id order by occurred_at, event_id rows unbounded preceding) as session_number
    from steps
)

select
    customer_id,
    session_number,
    min(occurred_at) as started_at,
    max(occurred_at) as ended_at,
    timestamp_diff(max(occurred_at), min(occurred_at), minute) as minutes,
    count(*) as events,
    countif(step = 'view') as views,
    countif(step = 'cart') as carts,
    countif(step = 'purchase') as purchases,
    max(utm_source) as utm_source
from numbered
group by customer_id, session_number
