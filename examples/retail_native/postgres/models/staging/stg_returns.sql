select
    order_item_id,
    returned_on::date as returned_on,
    coalesce(nullif(lower(trim(reason)), ''), 'unknown') as reason
from {{ source('retail', 'raw_returns') }}
