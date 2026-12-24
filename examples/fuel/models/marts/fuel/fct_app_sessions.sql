select
    session_id,
    user_name,
    session_number,
    started_at,
    date(started_at, 'Europe/Paris') as day_in_paris,
    timestamp_trunc(started_at, hour) as started_hour,
    format_timestamp('%H:%M', started_at) as start_time,
    timestamp_add(started_at, interval 30 minute) as expires_at,
    duration_seconds,
    pages,
    station_pages,
    stations,
    saw_a_station,
    landing_page,
    case
        when duration_seconds = 0 then 'bounce'
        when duration_seconds < 600 then 'short'
        else 'long'
    end as session_kind,
    round(safe_divide(station_pages, pages), 3) as station_page_rate

from {{ ref('int_app_sessions') }}
