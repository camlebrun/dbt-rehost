with prices as (

    select * from {{ ref('int_prices_deduplicated') }}

),

digits as (

    {% for n in range(10) %}select {{ n }} as n{% if not loop.last %} union all {% endif %}{% endfor %}

),

numbers as (

    select tens.n * 10 + ones.n as n
    from digits as tens
    cross join digits as ones

),

bounds as (

    select
        station_id,
        fuel_type,
        min(price_date) as first_date,
        max(price_date) as last_date

    from prices
    group by station_id, fuel_type

),

days as (

    select
        bounds.station_id,
        bounds.fuel_type,
        date_add(bounds.first_date, interval numbers.n day) as price_date

    from bounds
    cross join numbers
    where numbers.n <= date_diff(bounds.last_date, bounds.first_date, day)

),

joined as (

    select
        days.station_id,
        days.fuel_type,
        days.price_date,
        prices.price_eur,
        prices.updated_at,
        prices.price_id is not null as is_observed,
        count(prices.price_id) over (
            partition by days.station_id, days.fuel_type
            order by days.price_date
            rows between unbounded preceding and current row
        ) as known_prices

    from days
    left join prices
        on days.station_id = prices.station_id
        and days.fuel_type = prices.fuel_type
        and days.price_date = prices.price_date

)

select
    station_id,
    fuel_type,
    price_date,
    is_observed,
    max(price_eur) over (partition by station_id, fuel_type, known_prices) as price_eur,
    max(updated_at) over (partition by station_id, fuel_type, known_prices) as updated_at

from joined
