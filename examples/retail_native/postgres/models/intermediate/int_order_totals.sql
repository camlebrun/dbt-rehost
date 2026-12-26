select
    order_id,
    count(*) as line_count,
    count(distinct product_id) as product_count,
    sum(quantity) as units,
    sum(net_eur) as net_eur,
    sum(gross_eur) as gross_eur,
    count(*) filter (where is_returned) as returned_lines,
    sum(case when is_returned then net_eur else 0 end) as returned_eur,
    bool_or(is_returned) as has_return
from {{ ref('int_order_items_priced') }}
group by order_id
