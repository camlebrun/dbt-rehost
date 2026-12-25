select
    id as payment_id,
    order_id,
    method,
    cast(amount_cents as numeric) / 100 as amount,
    timestamp_seconds(paid_epoch) as paid_at,
    result = 'ok' as is_successful
from {{ source('retail', 'raw_payments') }}
where true
qualify row_number() over (partition by id order by paid_epoch) = 1
