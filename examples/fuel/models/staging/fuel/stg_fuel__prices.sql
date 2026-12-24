with source as (

    select * from {{ source('fuel', 'raw_prices') }}

),

typed as (

    select
        updated_at as updated_at_text,
        cast(station_id as int64) as station_id,
        upper(trim(fuel)) as fuel_type,
        safe_cast(replace(price_text, ',', '.') as numeric) as price_eur,
        parse_timestamp('%Y-%m-%d %H:%M:%S', updated_at) as updated_at,
        json_value(payload, '$.source') as source_name,
        safe_cast(regexp_extract(json_value(payload, '$.agent.version'), r'v(\d+)') as int64) as agent_version

    from source

)

select
    {{ surrogate_key(['station_id', 'fuel_type', 'updated_at_text']) }} as price_id,
    station_id,
    fuel_type,
    price_eur,
    updated_at,
    date(updated_at) as price_date,
    source_name,
    agent_version

from typed
