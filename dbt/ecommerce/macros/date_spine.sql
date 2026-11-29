{% macro date_spine(start_date, end_date) %}

    {{ return(
        adapter.dispatch('date_spine', 'ecommerce')(
            start_date, end_date
        )
    ) }}

{% endmacro %}


{% macro postgres__date_spine(start_date, end_date) %}

    select
        cast(
            generate_series(
                cast({{ start_date }} as date),
                cast({{ end_date }} as date),
                interval '1 day'
            ) as date
        ) as full_date

{% endmacro %}


{% macro databricks__date_spine(start_date, end_date) %}

    select
        explode(
            sequence(
                cast({{ start_date }} as date),
                cast({{ end_date }} as date),
                interval 1 day
            )
        ) as full_date

{% endmacro %}
