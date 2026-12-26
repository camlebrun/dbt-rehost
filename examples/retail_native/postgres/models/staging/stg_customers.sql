select
    id as customer_id,
    initcap(trim(name)) as customer_name,
    lower(email) as email,
    email ~ '^[^@ ]+@[^@ ]+$' as has_valid_email,
    case when strpos(email, '@') > 0 then lower(split_part(email, '@', 2)) end as email_domain,
    upper(trim(nullif(country, ''))) as country_code,
    to_date(birth_date, 'DD/MM/YYYY') as birth_date,
    regexp_replace(phone, '[^0-9+]', '', 'g') as phone,
    created_at::timestamp as created_at,
    preferences::json ->> 'channel' as preferred_channel,
    case when preferences::json ->> 'size' ~ '^-?[0-9]+$' then (preferences::json ->> 'size')::bigint end as shoe_size,
    coalesce(preferences::json ->> 'newsletter', 'false') = 'true' as wants_newsletter
from {{ source('retail', 'raw_customers') }}
