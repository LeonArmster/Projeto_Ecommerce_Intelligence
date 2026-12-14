with requested_periods as (

    select requested.year, requested.month
    from unnest(%s::integer[], %s::integer[])
        as requested(year, month)

)

select
    requested.year,
    requested.month,
    count(sales.order_date) as source_days,
    count(sales.order_date) filter (
        where sales.net_amount is null
    ) as missing_amount_days,
    sum(sales.net_amount) as net_sales

from requested_periods as requested

left join analytics_marts.fct_daily_sales as sales
    on sales.order_date >= make_date(requested.year, requested.month, 1)
    and sales.order_date < (
        make_date(requested.year, requested.month, 1) + interval '1 month'
    )::date

group by requested.year, requested.month
order by requested.year, requested.month
