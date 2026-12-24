with ranked as (

    select
        *,
        row_number() over (
            partition by station_id, fuel_type, price_date
            order by updated_at desc, source_name
        ) as position

    from {{ ref('stg_fuel__prices') }}
    where price_eur is not null

)

select
    price_id,
    station_id,
    fuel_type,
    price_date,
    price_eur,
    updated_at,
    source_name,
    agent_version

from ranked
where position = 1
