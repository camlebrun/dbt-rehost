{{ config(materialized='incremental', incremental_strategy='merge', unique_key='order_id') }}

with items as (
    select
        order_id,
        round(cast(sum(quantity * unit_price) as numeric), 2) as amount,
        string_agg(product, ', ' order by product) as products,
        -- DuckDB counts in HUGEINT, which the contract refuses without this cast.
        cast(countif(quantity > 1) as int64) as bulk_lines
    from {{ ref('stg_order_items') }}
    group by order_id
)

select
    o.order_id,
    o.customer_id,
    o.status,
    o.order_date,
    date_trunc(o.order_date, month) as order_month,
    format_date('%Y-%m', o.order_date) as month_label,
    date_diff(o.order_date, c.signup_date, day) as days_since_signup,
    cast(i.amount as numeric) as amount,
    i.products,
    i.bulk_lines
from {{ ref('stg_orders') }} as o
inner join items as i on o.order_id = i.order_id
left join {{ ref('stg_customers') }} as c on o.customer_id = c.customer_id
{% if is_incremental() %}
where o.order_date >= (select date_sub(max(order_date), interval 30 day) from {{ this }})
{% endif %}
