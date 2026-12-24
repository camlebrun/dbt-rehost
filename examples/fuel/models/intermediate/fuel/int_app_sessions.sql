with events as (

    select
        *,
        lag(occurred_at) over (partition by user_name order by occurred_at, page) as previous_at

    from {{ ref('stg_fuel__app_events') }}

),

flagged as (

    select
        *,
        if(previous_at is null or timestamp_diff(occurred_at, previous_at, minute) >= 30, 1, 0) as starts_session

    from events

),

numbered as (

    select
        *,
        sum(starts_session) over (
            partition by user_name
            order by occurred_at, page
            rows between unbounded preceding and current row
        ) as session_number

    from flagged

)

select
    {{ surrogate_key(['user_name', 'session_number']) }} as session_id,
    user_name,
    session_number,
    min(occurred_at) as started_at,
    timestamp_diff(max(occurred_at), min(occurred_at), second) as duration_seconds,
    count(*) as pages,
    countif(is_station_page) as station_pages,
    count(distinct station_id) as stations,
    logical_or(is_station_page) as saw_a_station,
    array_agg(page ignore nulls order by occurred_at limit 1)[safe_offset(0)] as landing_page

from numbered
group by user_name, session_number
