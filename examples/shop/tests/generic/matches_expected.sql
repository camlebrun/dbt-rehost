{# Every row and value of `expected`, no more and no less. Portable as it is:
   dbt-portable only reads models/, macros/ and seeds/. #}
{% test matches_expected(model, expected, key, columns) %}
select coalesce(actual.{{ key }}, expected.{{ key }}) as {{ key }}
from {{ model }} as actual
full outer join {{ expected }} as expected on actual.{{ key }} = expected.{{ key }}
where actual.{{ key }} is null
    or expected.{{ key }} is null
    {% for column in columns %}
    or actual.{{ column }} is distinct from expected.{{ column }}
    {% endfor %}
{% endtest %}
