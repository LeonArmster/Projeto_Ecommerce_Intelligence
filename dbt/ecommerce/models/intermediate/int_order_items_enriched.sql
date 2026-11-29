with order_items as (

    select *
    from {{ ref('stg_order_items') }}

),

products as (

    select *
    from {{ ref('stg_products') }}

),

enriched as (

    select
        oi.order_item_id,
        oi.order_id,
        oi.product_id,
        p.category,
        p.brand,
        p.weight_kg,
        oi.quantity,
        oi.unit_price,
        oi.discount_pct,

        cast(
            oi.quantity * oi.unit_price
            as decimal(24, 2)
        ) as gross_amount,

        cast(
            oi.quantity
            * oi.unit_price
            * oi.discount_pct
            as decimal(24, 6)
        ) as discount_amount,

        cast(
            oi.quantity
            * oi.unit_price
            * (1 - oi.discount_pct)
            as decimal(24, 6)
        ) as net_amount

    from order_items oi

    left join products p
        on oi.product_id = p.product_id

)

select *
from enriched
