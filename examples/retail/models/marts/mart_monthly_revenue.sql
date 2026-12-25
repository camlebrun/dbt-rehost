with months as (
    select
        date_trunc(order_date, month) as month,
        sum(net_eur) as net_eur,
        count(distinct customer_id) as customers
    from {{ ref('fct_orders') }}
    where status != 'cancelled'
    group by 1
)

select
    month,
    format_date('%b %Y', month) as label,
    net_eur,
    customers,
    round(safe_divide(net_eur, customers), 2) as eur_per_customer,
    net_eur - lag(net_eur) over (order by month) as change_eur,
    round(100 * safe_divide(net_eur - lag(net_eur, 12) over (order by month), lag(net_eur, 12) over (order by month)), 1) as yearly_change_percent,
    round(100 * net_eur / sum(net_eur) over (), 2) as share_percent,
    date_diff(date_add(month, interval 1 month), month, day) as days_in_month
from months
