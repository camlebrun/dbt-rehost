select
    valid_from::date as valid_from,
    currency,
    rate::numeric as rate_to_eur
from {{ source('retail', 'raw_exchange_rates') }}
