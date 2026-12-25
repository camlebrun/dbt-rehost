select
    id as order_id,
    customer_id,
    parse_timestamp('%Y-%m-%dT%H:%M:%SZ', ordered_at) as ordered_at,
    date(parse_timestamp('%Y-%m-%dT%H:%M:%SZ', ordered_at)) as order_date,
    lower(status) as status,
    currency,
    tags,
    case
        when regexp_contains(coupon, r'(?i)^save-?[0-9]+$') then safe_cast(regexp_extract(coupon, r'[0-9]+') as int64)
    end as coupon_percent
from {{ source('retail', 'raw_orders') }}
