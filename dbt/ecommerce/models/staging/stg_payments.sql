with source as (

    select *
    from {{ source('ecommerce_raw', 'payments') }}

),

renamed as (

    select
        payment_id,
        order_id,
        payment_method,

        cast(payment_amount as decimal(18, 2))
            as payment_amount,

        installments,
        payment_status,
        paid_at

    from source

)

select *
from renamed
