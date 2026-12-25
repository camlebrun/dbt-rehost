with customers as (
    select
        customer_id,
        date_diff(date '2024-05-01', max(order_date), day) as recency,
        count(*) as frequency,
        sum(net_eur) as monetary
    from {{ ref('fct_orders') }}
    where status != 'cancelled'
    group by customer_id
),

scored as (
    select
        *,
        ntile(5) over (order by recency desc, customer_id) as r,
        ntile(5) over (order by frequency, customer_id) as f,
        ntile(5) over (order by monetary, customer_id) as m
    from customers
)

select
    customer_id, recency, frequency, monetary, r, f, m,
    format('%d%d%d', r, f, m) as score,
    case
        when r >= 4 and f >= 4 then 'champion'
        when r <= 2 and f >= 4 then 'at risk'
        when r >= 4 then 'recent'
        else 'other'
    end as segment,
    round(percent_rank() over (order by monetary), 4) as monetary_rank
from scored
