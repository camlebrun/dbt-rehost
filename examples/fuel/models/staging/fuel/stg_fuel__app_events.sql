with source as (

    select * from {{ source('fuel', 'raw_app_events') }}

)

select
    lower(user_name) as user_name,
    parse_timestamp('%Y-%m-%d %H:%M:%S', occurred_at) as occurred_at,
    page,
    regexp_contains(page, r'^/station/\d+') as is_station_page,
    safe_cast(regexp_extract(page, r'^/station/(\d+)') as int64) as station_id

from source
