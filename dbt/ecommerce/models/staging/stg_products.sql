with source as (

    select *
    from {{ source('ecommerce_raw', 'products') }}

),

renamed as (

    select
        product_id,
        category,
        brand,

        cast(base_price as decimal(18, 2))
            as base_price,

        cast(weight_kg as decimal(18, 4))
            as weight_kg

    from source

)

select *
from renamed
