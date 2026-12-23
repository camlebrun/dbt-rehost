select
    safe_cast(customer_id as int64) as customer_id,
    lower(trim(email)) as email,
    if(country is null or country = "", "unknown", upper(country)) as country,
    safe_cast(signup_date as date) as signup_date,
    regexp_contains(lower(email), r'@example\.com') as is_internal
from {{ ref('raw_customers') }}
