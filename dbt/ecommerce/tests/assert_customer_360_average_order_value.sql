select
    customer_id,
    completed_orders,
    lifetime_revenue,
    average_order_value

from {{ ref('mart_customer_360') }}

where
    average_order_value is null

    or (
        completed_orders = 0
        and round(cast(average_order_value as decimal(28, 6)), 2) <> 0
    )

    or (
        completed_orders > 0
        and round(
            cast(lifetime_revenue as decimal(28, 6))
            / cast(completed_orders as decimal(18, 2)),
            2
        ) <> round(
            cast(average_order_value as decimal(28, 6)),
            2
        )
    )
