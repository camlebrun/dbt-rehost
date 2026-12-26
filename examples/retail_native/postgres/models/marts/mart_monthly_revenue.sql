with months as (
    select
        date_trunc('month', order_date)::date as month,
        sum(net_eur) as net_eur,
        count(distinct customer_id) as customers
    from {{ ref('fct_orders') }}
    where status != 'cancelled'
    group by 1
)

select
    month,
    to_char(month, 'Mon YYYY') as label,
    net_eur,
    customers,
    round(net_eur / nullif(customers, 0), 2) as eur_per_customer,
    net_eur - lag(net_eur) over (order by month) as change_eur,
    round(100 * (net_eur - lag(net_eur, 12) over (order by month)) / nullif(lag(net_eur, 12) over (order by month), 0), 1)
        as yearly_change_percent,
    round(100 * net_eur / sum(net_eur) over (), 2) as share_percent,
    (month + interval '1 month')::date - month as days_in_month
from months
