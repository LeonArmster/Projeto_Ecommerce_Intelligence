with order_items as (

    select *
    from {{ ref('int_order_items_enriched') }}

),

aggregated as (

    select
        order_id,

        count(*) as item_count,
        count(distinct product_id) as distinct_products,
        sum(quantity) as total_quantity,

        cast(
            sum(gross_amount)
            as decimal(28, 2)
        ) as gross_amount,

        cast(
            sum(discount_amount)
            as decimal(28, 6)
        ) as discount_amount,

        cast(
            sum(net_amount)
            as decimal(28, 6)
        ) as net_amount,

        cast(
            sum(weight_kg * quantity)
            as decimal(28, 4)
        ) as total_weight_kg

    from order_items

    group by order_id

)

select *
from aggregated
