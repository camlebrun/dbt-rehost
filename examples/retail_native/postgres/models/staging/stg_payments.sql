select distinct on (id)
    id as payment_id,
    order_id,
    method,
    amount_cents::numeric / 100 as amount,
    to_timestamp(paid_epoch) at time zone 'UTC' as paid_at,
    result = 'ok' as is_successful
from {{ source('retail', 'raw_payments') }}
order by id, paid_epoch
