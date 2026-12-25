select
    day as date_day,
    extract(year from day) as year,
    extract(quarter from day) as quarter,
    extract(isoweek from day) as iso_week,
    extract(dayofweek from day) as day_of_week,
    format_date('%A', day) as day_name,
    format_date('%Y-%m', day) as year_month,
    date_trunc(day, week(monday)) as week_start,
    last_day(day, month) as month_end,
    extract(dayofweek from day) in (1, 7) as is_weekend
from unnest(generate_date_array(date '2023-01-01', date '2024-04-30')) as day
