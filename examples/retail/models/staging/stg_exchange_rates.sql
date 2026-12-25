select
    cast(valid_from as date) as valid_from,
    currency,
    cast(rate as numeric) as rate_to_eur
from {{ source('retail', 'raw_exchange_rates') }}
