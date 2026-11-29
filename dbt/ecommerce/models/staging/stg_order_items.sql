with source as (

    select *
    from {{ source('ecommerce_raw', 'order_items') }}

),

renamed as (

    select
        order_item_id,
        order_id,
        product_id,
        quantity,

        cast(unit_price as decimal(18, 2))
            as unit_price,

        cast(discount_pct as decimal(9, 4))
            as discount_pct

    from source

)

select *
from renamed
