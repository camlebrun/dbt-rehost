select
    order_id,
    countif(is_successful) as successful_payments,
    countif(not is_successful) as failed_payments,
    min(if(is_successful, paid_at, null)) as first_paid_at
from {{ ref('stg_payments') }}
group by order_id
