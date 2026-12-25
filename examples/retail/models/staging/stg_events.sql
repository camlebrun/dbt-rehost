select
    id as event_id,
    customer_id,
    cast(occurred_at as timestamp) as occurred_at,
    split(url, '?')[offset(0)] as page_url,
    regexp_extract(url, r'utm_source=([a-z]+)') as utm_source,
    regexp_extract(url, r'https://[^/]+/([a-z]+)/') as page_type,
    json_extract_scalar(payload, '$.step') as step,
    coalesce(json_extract_scalar(payload, '$.device.os'), 'unknown') as device_os,
    payload
from {{ source('retail', 'raw_events') }}
