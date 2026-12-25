{{ config(
    materialized='incremental',
    unique_key='order_id',
    partition_by={'field': 'order_date', 'data_type': 'date', 'granularity': 'month'},
    cluster_by=['customer_id']
) }}

select
    orders.order_id,
    orders.customer_id,
    orders.ordered_at,
    orders.order_date,
    datetime(orders.ordered_at, 'America/New_York') as ordered_at_in_new_york,
    timestamp_trunc(orders.ordered_at, hour) as ordered_hour,
    orders.status,
    orders.currency,
    totals.line_count,
    totals.units,
    totals.net_eur,
    round(totals.net_eur * (1 - ifnull(orders.coupon_percent, 0) / 100), 2) as paid_eur,
    round(safe_divide(totals.gross_eur - totals.net_eur, totals.gross_eur), 4) as discount_rate,
    totals.has_return,
    ifnull(payments.successful_payments, 0) > 0 as is_paid,
    timestamp_diff(payments.first_paid_at, orders.ordered_at, minute) as minutes_to_pay
from {{ ref('stg_orders') }} as orders
inner join {{ ref('int_order_totals') }} as totals on orders.order_id = totals.order_id
left join {{ ref('int_order_payments') }} as payments on orders.order_id = payments.order_id
{% if is_incremental() %}
where orders.order_date >= (select date_sub(max(order_date), interval 30 day) from {{ this }})
{% endif %}
