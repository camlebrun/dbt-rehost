-- The three best products of each category and quarter.
with sales as (
    select
        date_trunc('quarter', orders.order_date)::date as quarter,
        items.product_id,
        sum(items.net_eur) as net_eur
    from {{ ref('int_order_items_priced') }} as items
    inner join {{ ref('fct_orders') }} as orders using (order_id)
    group by 1, 2
),

ranked as (
    select
        sales.quarter,
        products.category,
        sales.product_id,
        products.title,
        sales.net_eur,
        rank() over (partition by sales.quarter, products.category order by sales.net_eur desc, sales.product_id) as position
    from sales
    inner join {{ ref('dim_products') }} as products on sales.product_id = products.product_id
)

select * from ranked
where position <= 3
