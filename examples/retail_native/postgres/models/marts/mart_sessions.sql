select
    {{ surrogate_key(['customer_id', 'session_number']) }} as session_id,
    customer_id,
    session_number,
    started_at,
    minutes,
    events,
    views,
    carts,
    purchases,
    coalesce(utm_source, 'direct') as utm_source,
    purchases::numeric / nullif(events, 0) as purchase_share,
    extract(hour from started_at)::bigint as started_hour,
    to_char(started_at, 'DD/MM/YYYY HH24:MI') as label
from {{ ref('int_event_sessions') }}
