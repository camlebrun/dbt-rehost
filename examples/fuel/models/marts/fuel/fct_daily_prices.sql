{{ config(materialized='incremental', unique_key='daily_price_id') }}

with prices as (

    select * from {{ ref('int_prices_filled') }}

),

compared as (

    select
        station_id,
        fuel_type,
        price_date,
        price_eur,
        is_observed,
        updated_at,
        lag(price_eur) over (partition by station_id, fuel_type order by price_date) as previous_price_eur,
        avg(price_eur) over (
            partition by station_id, fuel_type
            order by price_date
            rows between 6 preceding and current row
        ) as average_7_days

    from prices

)

select
    {{ surrogate_key(['station_id', 'fuel_type', 'price_date']) }} as daily_price_id,
    station_id,
    fuel_type,
    price_date,
    price_eur,
    is_observed,
    price_eur - previous_price_eur as change_eur,
    round(safe_divide(price_eur - previous_price_eur, previous_price_eur) * 100, 2) as change_percent,
    round(average_7_days, 4) as average_7_days,
    date_diff(price_date, date(updated_at), day) as days_since_change,
    extract(dayofweek from price_date) in (1, 7) as is_weekend

from compared
{% if is_incremental() %}
where price_date >= (select date_sub(max(price_date), interval 7 day) from {{ this }})
{% endif %}
