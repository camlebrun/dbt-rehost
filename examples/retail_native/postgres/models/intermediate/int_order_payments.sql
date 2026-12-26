select
    order_id,
    count(*) filter (where is_successful) as successful_payments,
    count(*) filter (where not is_successful) as failed_payments,
    min(paid_at) filter (where is_successful) as first_paid_at
from {{ ref('stg_payments') }}
group by order_id
