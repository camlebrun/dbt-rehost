-- One row per day between the first and the last price of each station and fuel.
select station_id, fuel_type
from {{ ref('fct_daily_prices') }}
group by station_id, fuel_type
having count(*) != date_diff(max(price_date), min(price_date), day) + 1
