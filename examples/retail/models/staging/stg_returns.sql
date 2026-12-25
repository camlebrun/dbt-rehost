select
    order_item_id,
    cast(returned_on as date) as returned_on,
    ifnull(nullif(lower(trim(reason)), ''), 'unknown') as reason
from {{ source('retail', 'raw_returns') }}
