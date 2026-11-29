{% macro iso_day_of_week(date_expression) %}

    {{ return(
        adapter.dispatch('iso_day_of_week', 'ecommerce')(
            date_expression
        )
    ) }}

{% endmacro %}


{% macro postgres__iso_day_of_week(date_expression) %}

    extract(isodow from {{ date_expression }})

{% endmacro %}


{% macro databricks__iso_day_of_week(date_expression) %}

    weekday({{ date_expression }}) + 1

{% endmacro %}


{% macro iso_year(date_expression) %}

    {{ return(
        adapter.dispatch('iso_year', 'ecommerce')(
            date_expression
        )
    ) }}

{% endmacro %}


{% macro postgres__iso_year(date_expression) %}

    extract(isoyear from {{ date_expression }})

{% endmacro %}


{% macro databricks__iso_year(date_expression) %}

    extract(YEAROFWEEK from {{ date_expression }})

{% endmacro %}


{% macro month_name(date_expression) %}

    {{ return(
        adapter.dispatch('month_name', 'ecommerce')(
            date_expression
        )
    ) }}

{% endmacro %}


{% macro postgres__month_name(date_expression) %}

    trim(to_char({{ date_expression }}, 'Month'))

{% endmacro %}


{% macro databricks__month_name(date_expression) %}

    date_format({{ date_expression }}, 'MMMM')

{% endmacro %}
