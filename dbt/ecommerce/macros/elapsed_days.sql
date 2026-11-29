{% macro elapsed_days(start_at, end_at) %}

    {{ return(
        adapter.dispatch('elapsed_days', 'ecommerce')(
            start_at, end_at
        )
    ) }}

{% endmacro %}


{% macro postgres__elapsed_days(start_at, end_at) %}

    extract(
        epoch from (
            {{ end_at }} - {{ start_at }}
        )
    ) / 86400.0

{% endmacro %}


{% macro databricks__elapsed_days(start_at, end_at) %}

    timestampdiff(
        MICROSECOND,
        {{ start_at }},
        {{ end_at }}
    ) / 86400000000.0

{% endmacro %}
