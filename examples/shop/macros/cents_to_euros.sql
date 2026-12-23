{% macro cents_to_euros(column) %}
    safe_divide(cast({{ column }} as numeric), 100)
{% endmacro %}
