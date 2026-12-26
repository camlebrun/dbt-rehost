select
    day as date_day,
    extract(year from day)::bigint as year,
    extract(quarter from day)::bigint as quarter,
    extract(week from day)::bigint as iso_week,
    extract(dow from day)::bigint + 1 as day_of_week,
    to_char(day, 'FMDay') as day_name,
    to_char(day, 'YYYY-MM') as year_month,
    date_trunc('week', day)::date as week_start,
    (date_trunc('month', day) + interval '1 month' - interval '1 day')::date as month_end,
    extract(dow from day) in (0, 6) as is_weekend
from (
    select series::date as day
    from generate_series(date '2023-01-01', date '2024-04-30', interval '1 day') as series
) as days
