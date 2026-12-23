select
    order_month,
    countif(status = 'paid') as paid_orders,
    sum(if(status = 'paid', amount, 0)) as revenue,
    round(safe_divide(countif(status = 'cancelled'), count(*)), 2) as cancel_rate,
    approx_quantiles(amount, 2)[offset(1)] as median_amount
from {{ ref('fct_orders') }}
group by order_month
