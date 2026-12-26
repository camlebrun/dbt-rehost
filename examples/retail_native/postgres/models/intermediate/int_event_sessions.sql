-- A session ends after a day without an event.
with steps as (
    select
        event_id, customer_id, occurred_at, step, device_os, utm_source,
        trunc(extract(epoch from occurred_at - lag(occurred_at) over (partition by customer_id order by occurred_at, event_id)) / 3600)
            as hours_since_last
    from {{ ref('stg_events') }}
),

numbered as (
    select
        *,
        sum(case when hours_since_last is null or hours_since_last >= 24 then 1 else 0 end)
            over (partition by customer_id order by occurred_at, event_id rows unbounded preceding) as session_number
    from steps
)

select
    customer_id,
    session_number,
    min(occurred_at) as started_at,
    max(occurred_at) as ended_at,
    trunc(extract(epoch from max(occurred_at) - min(occurred_at)) / 60)::bigint as minutes,
    count(*) as events,
    count(*) filter (where step = 'view') as views,
    count(*) filter (where step = 'cart') as carts,
    count(*) filter (where step = 'purchase') as purchases,
    max(utm_source) as utm_source
from numbered
group by customer_id, session_number
