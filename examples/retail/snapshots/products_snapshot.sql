{% snapshot products_snapshot %}
{{ config(target_schema=target.schema, unique_key='product_id', strategy='check', check_cols=['list_price', 'is_active']) }}
select product_id, sku, list_price, is_active from {{ ref('stg_products') }}
{% endsnapshot %}
