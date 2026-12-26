{{ config(materialized='incremental', unique_key='order_id') }}

select
    orders.order_id,
    orders.customer_id,
    orders.ordered_at,
    orders.order_date,
    orders.ordered_at at time zone 'UTC' at time zone 'America/New_York' as ordered_at_in_new_york,
    date_trunc('hour', orders.ordered_at) as ordered_hour,
    orders.status,
    orders.currency,
    totals.line_count,
    totals.units,
    totals.net_eur,
    round(totals.net_eur * (1 - coalesce(orders.coupon_percent, 0)::numeric / 100), 2) as paid_eur,
    round((totals.gross_eur - totals.net_eur) / nullif(totals.gross_eur, 0), 4) as discount_rate,
    totals.has_return,
    coalesce(payments.successful_payments, 0) > 0 as is_paid,
    trunc(extract(epoch from payments.first_paid_at - orders.ordered_at) / 60)::bigint as minutes_to_pay
from {{ ref('stg_orders') }} as orders
inner join {{ ref('int_order_totals') }} as totals on orders.order_id = totals.order_id
left join {{ ref('int_order_payments') }} as payments on orders.order_id = payments.order_id
{% if is_incremental() %}
where orders.order_date >= (select max(order_date) - 30 from {{ this }})
{% endif %}
