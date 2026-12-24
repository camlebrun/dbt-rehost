select
    price_id,
    station_id,
    fuel_type,
    price_date, -- the last day with a price
    price_eur

from {{ ref('int_prices_deduplicated') }}
where price_eur > 0
qualify
    row_number() over (
        partition by station_id, fuel_type
        order by price_date desc, updated_at desc
    ) = 1
