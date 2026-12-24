with source as (

    select * from {{ source('fuel', 'raw_stations') }}

),

renamed as (

    select
        cast(station_id as int64) as station_id,
        initcap(regexp_replace(trim(name), r'\s+', ' ')) as station_name,
        upper(city) as city,
        left(postcode, 2) as department,
        safe_cast(latitude as float64) as latitude,
        safe_cast(longitude as float64) as longitude,
        nullif(services, '') as services,
        if(services = '', 0, array_length(split(services, ';'))) as service_count,
        split(services, ';')[safe_offset(0)] as main_service,
        contains_substr(services, 'lavage') as has_car_wash

    from source

)

select * from renamed
