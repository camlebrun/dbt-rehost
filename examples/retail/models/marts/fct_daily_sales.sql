{{ config(
    materialized='incremental',
    incremental_strategy='insert_overwrite',
    partition_by={'field': 'date_day', 'data_type': 'date', 'granularity': 'month'}
) }}

select
    dates.date_day,
    count(orders.order_id) as orders,
    coalesce(sum(orders.net_eur), 0) as net_eur,
    sum(coalesce(sum(orders.net_eur), 0)) over (
        partition by date_trunc(dates.date_day, month) order by dates.date_day
    ) as month_to_date_eur,
    avg(coalesce(sum(orders.net_eur), 0)) over (order by dates.date_day rows between 6 preceding and current row) as average_7_days
from {{ ref('dim_dates') }} as dates
left join {{ ref('fct_orders') }} as orders on dates.date_day = orders.order_date and orders.status != 'cancelled'
group by dates.date_day
