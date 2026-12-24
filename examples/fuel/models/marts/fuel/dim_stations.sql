with stations as (

    select * from {{ ref('stg_fuel__stations') }}

),

fuels as (

    select distinct station_id, fuel_type
    from {{ ref('int_prices_deduplicated') }}

),

fuel_lists as (

    select
        station_id,
        string_agg(fuel_type, ', ' order by fuel_type) as fuels

    from fuels
    group by station_id

),

activity as (

    select
        station_id,
        min(price_date) as first_price_date,
        max(updated_at) as last_updated_at

    from {{ ref('int_prices_deduplicated') }}
    group by station_id

)

select
    stations.station_id as station_id,
    stations.station_name as station_name,
    stations.city as city,
    stations.department as department,
    stations.latitude as latitude,
    cast(stations.service_count as int64) as service_count,
    coalesce(stations.has_car_wash, false) as has_car_wash,
    fuel_lists.fuels,
    activity.first_price_date,
    activity.last_updated_at

from stations
left join fuel_lists on stations.station_id = fuel_lists.station_id
left join activity on stations.station_id = activity.station_id
