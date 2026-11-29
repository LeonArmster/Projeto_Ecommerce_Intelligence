{{ config(materialized='table') }}

with date_spine as (

    {{ date_spine("'2022-01-01'", "'2030-12-31'") }}

),

final as (

    select
        {{ date_key('full_date') }}
            as date_key,

        full_date,

        cast(extract(year from full_date) as integer)
            as year,

        cast(extract(quarter from full_date) as integer)
            as quarter,

        cast(extract(month from full_date) as integer)
            as month,

        {{ month_name('full_date') }}
            as month_name,

        cast(extract(day from full_date) as integer)
            as day_of_month,

        cast({{ iso_day_of_week('full_date') }} as integer)
            as day_of_week_iso,

        cast(extract(week from full_date) as integer)
            as week_of_year_iso,

        cast({{ iso_year('full_date') }} as integer)
            as iso_year,

        ({{ iso_day_of_week('full_date') }} in (6, 7))
            as is_weekend

    from date_spine

)

select *
from final
