{{ config(materialized='incremental', incremental_strategy='merge', unique_key='order_id') }}

select
    order_id,
    string_agg(distinct method, ',' order by method) as methods,
    count(*) as payments
from {{ ref('stg_payments') }}
group by order_id
