select
    order_id,
    count(*) as line_count,
    count(distinct product_id) as product_count,
    sum(quantity) as units,
    sum(net_eur) as net_eur,
    sum(gross_eur) as gross_eur,
    countif(is_returned) as returned_lines,
    sum(if(is_returned, net_eur, 0)) as returned_eur,
    logical_or(is_returned) as has_return
from {{ ref('int_order_items_priced') }}
group by order_id
