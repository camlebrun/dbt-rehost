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
    safe_divide(purchases, events) as purchase_share,
    extract(hour from started_at) as started_hour,
    format_timestamp('%d/%m/%Y %H:%M', started_at) as label
from {{ ref('int_event_sessions') }}
