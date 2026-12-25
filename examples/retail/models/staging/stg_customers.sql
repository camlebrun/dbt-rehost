select
    id as customer_id,
    initcap(trim(name)) as customer_name,
    lower(email) as email,
    regexp_contains(email, r'^[^@ ]+@[^@ ]+$') as has_valid_email,
    if(strpos(email, '@') > 0, lower(split(email, '@')[safe_offset(1)]), null) as email_domain,
    upper(trim(nullif(country, ''))) as country_code,
    parse_date('%d/%m/%Y', birth_date) as birth_date,
    regexp_replace(phone, r'[^0-9+]', '') as phone,
    cast(created_at as timestamp) as created_at,
    json_extract_scalar(preferences, '$.channel') as preferred_channel,
    safe_cast(json_extract_scalar(preferences, '$.size') as int64) as shoe_size,
    ifnull(json_extract_scalar(preferences, '$.newsletter'), 'false') = 'true' as wants_newsletter
from {{ source('retail', 'raw_customers') }}
