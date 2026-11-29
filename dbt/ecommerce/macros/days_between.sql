{% macro days_between(start_date, end_date) %}

    {{ return(
        adapter.dispatch('days_between', 'ecommerce')(
            start_date, end_date
        )
    ) }}

{% endmacro %}


{% macro postgres__days_between(start_date, end_date) %}

    (
        cast({{ end_date }} as date)
        - cast({{ start_date }} as date)
    )

{% endmacro %}


{% macro databricks__days_between(start_date, end_date) %}

    datediff(
        cast({{ end_date }} as date),
        cast({{ start_date }} as date)
    )

{% endmacro %}
