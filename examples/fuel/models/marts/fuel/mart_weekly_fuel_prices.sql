with weekly as (

    select
        fuel_type,
        date_trunc(price_date, isoweek) as week_start,
        count(distinct station_id) as stations,
        countif(is_observed) as observed_prices,
        round(avg(price_eur), 4) as average_eur,
        min(price_eur) as min_eur,
        max(price_eur) as max_eur

    from {{ ref('int_prices_filled') }}
    group by fuel_type, date_trunc(price_date, isoweek)

)

select
    {{ surrogate_key(['fuel_type', 'week_start']) }} as weekly_id,
    fuel_type,
    week_start,
    date_add(week_start, interval 6 day) as week_end,
    concat(format_date('%Y-%m-%d', week_start), ' ', fuel_type) as label,
    extract(isoweek from week_start) as iso_week,
    date_diff(week_start, date '2024-01-01', isoweek) as weeks_since_2024,
    stations,
    observed_prices,
    average_eur,
    min_eur,
    max_eur,
    round(average_eur - lag(average_eur) over (partition by fuel_type order by week_start), 4) as weekly_change_eur

from weekly
