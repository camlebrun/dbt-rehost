select
    id as order_id,
    customer_id,
    ordered_at::timestamptz at time zone 'UTC' as ordered_at,
    (ordered_at::timestamptz at time zone 'UTC')::date as order_date,
    lower(status) as status,
    currency,
    tags,
    case when coupon ~* '^save-?[0-9]+$' then substring(coupon from '[0-9]+')::bigint end as coupon_percent
from {{ source('retail', 'raw_orders') }}
