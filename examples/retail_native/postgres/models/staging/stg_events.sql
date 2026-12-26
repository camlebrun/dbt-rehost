select
    id as event_id,
    customer_id,
    occurred_at::timestamp as occurred_at,
    split_part(url, '?', 1) as page_url,
    substring(url from 'utm_source=([a-z]+)') as utm_source,
    substring(url from 'https://[^/]+/([a-z]+)/') as page_type,
    payload::json ->> 'step' as step,
    coalesce(payload::json #>> '{device,os}', 'unknown') as device_os,
    payload
from {{ source('retail', 'raw_events') }}
