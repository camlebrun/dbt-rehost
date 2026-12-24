with monthly as (

    select
        date_trunc(prices.price_date, month) as price_month,
        prices.fuel_type,
        prices.station_id,
        round(avg(prices.price_eur), 4) as average_eur,
        round(stddev_samp(cast(prices.price_eur as float64)), 4) as deviation_eur,
        count(*) as days

    from {{ ref('int_prices_filled') }} as prices
    group by date_trunc(prices.price_date, month), prices.fuel_type, prices.station_id

),

ranked as (

    select
        *,
        rank() over (partition by price_month, fuel_type order by average_eur, station_id) as price_rank,
        average_eur - min(average_eur) over (partition by price_month, fuel_type) as above_cheapest_eur,
        count(*) over (partition by price_month, fuel_type) as ranked_stations

    from monthly

)

select
    {{ surrogate_key(['price_month', 'fuel_type', 'ranked.station_id']) }} as ranking_id,
    ranked.price_month,
    last_day(ranked.price_month) as month_end,
    ranked.fuel_type,
    ranked.station_id,
    stations.station_name,
    ranked.average_eur,
    ranked.deviation_eur,
    ranked.days,
    ranked.price_rank,
    ranked.above_cheapest_eur,
    ranked.price_rank = 1 as is_cheapest,
    concat(cast(ranked.price_rank as string), '/', cast(ranked.ranked_stations as string)) as position_label

from ranked
inner join {{ ref('dim_stations') }} as stations on ranked.station_id = stations.station_id
