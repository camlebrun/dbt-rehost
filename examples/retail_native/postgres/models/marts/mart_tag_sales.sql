select
    tags.tag,
    count(*) as orders,
    sum(orders.net_eur) as net_eur,
    string_agg(distinct orders.currency, '/' order by orders.currency) as currencies
from {{ ref('int_order_tags') }} as tags
inner join {{ ref('fct_orders') }} as orders on tags.order_id = orders.order_id
group by tags.tag
