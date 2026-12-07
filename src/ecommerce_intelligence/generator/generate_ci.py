"""Generate a small, deterministic dataset for isolated dbt CI runs."""

import logging
from datetime import date
from pathlib import Path

import pandas as pd

from ecommerce_intelligence.config.config import (
    ci_data_dir,
    processed_dir,
    raw_dir,
)
from ecommerce_intelligence.generator.customer import generate_customers
from ecommerce_intelligence.generator.order_items import generate_order_items
from ecommerce_intelligence.generator.orders import generate_orders
from ecommerce_intelligence.generator.payments import generate_payments
from ecommerce_intelligence.generator.parquet_io import save_parquet
from ecommerce_intelligence.generator.products import generate_products
from ecommerce_intelligence.generator.reviews import generate_daily_reviews
from ecommerce_intelligence.generator.shipments import (
    apply_shipment_reference_date,
    generate_shipments,
)
from ecommerce_intelligence.transform.parquet_csv import parquet_to_csv


LOGGER = logging.getLogger(__name__)

REFERENCE_DATE = date(2025, 12, 31)
TABLES = (
    "customers",
    "products",
    "orders",
    "order_items",
    "payments",
    "shipments",
    "reviews",
)


def _validate_reference(
    child: pd.DataFrame,
    child_column: str,
    parent: pd.DataFrame,
    parent_column: str,
) -> None:
    invalid_ids = set(child[child_column]) - set(parent[parent_column])
    if invalid_ids:
        raise ValueError(
            f"{child_column} contains IDs without a matching "
            f"{parent_column}: {sorted(invalid_ids)[:5]}"
        )


def _validate_dataset(datasets: dict[str, pd.DataFrame]) -> None:
    expected_counts = {
        "customers": 100,
        "products": 20,
        "orders": 1_000,
    }

    if tuple(datasets) != TABLES:
        raise ValueError("The CI dataset must contain all seven RAW entities.")

    for name, dataset in datasets.items():
        if dataset.empty:
            raise ValueError(f"The generated {name} entity is empty.")

    for name, expected_count in expected_counts.items():
        if len(datasets[name]) != expected_count:
            raise ValueError(
                f"Expected {expected_count} {name}, got {len(datasets[name])}."
            )

    customers = datasets["customers"]
    products = datasets["products"]
    orders = datasets["orders"]
    order_items = datasets["order_items"]
    payments = datasets["payments"]
    shipments = datasets["shipments"]
    reviews = datasets["reviews"]

    _validate_reference(orders, "customer_id", customers, "customer_id")
    _validate_reference(order_items, "order_id", orders, "order_id")
    _validate_reference(order_items, "product_id", products, "product_id")
    _validate_reference(payments, "order_id", orders, "order_id")
    _validate_reference(shipments, "order_id", orders, "order_id")
    _validate_reference(reviews, "order_id", shipments, "order_id")

    customer_completed_orders = (
        orders.loc[orders["order_status"] == "completed"]
        .groupby("customer_id")
        .size()
    )
    if customer_completed_orders.get(1, 0) < 2:
        raise ValueError("The CI dataset must include a repeat customer.")
    if customer_completed_orders.get(100, 0) != 0:
        raise ValueError(
            "Customer 100 must have no completed orders in the CI dataset."
        )
    if not {"completed", "cancelled"}.issubset(set(orders["order_status"])):
        raise ValueError(
            "The CI dataset must include completed and cancelled orders."
        )
    if orders["order_date"].dt.to_period("M").nunique() < 2:
        raise ValueError("Orders must span multiple calendar months.")

    delayed = (
        shipments["delivered_at"]
        > shipments["estimated_delivery_date"]
    )
    if not delayed.any():
        raise ValueError("The CI dataset must include a delayed shipment.")

    reference_limit = pd.Timestamp(REFERENCE_DATE) + pd.Timedelta(days=1)
    date_columns = {
        "customers": ("created_at",),
        "orders": ("order_date",),
        "payments": ("paid_at",),
        "shipments": ("shipped_at", "delivered_at"),
        "reviews": ("created_at",),
    }
    for entity, columns in date_columns.items():
        for column in columns:
            values = pd.to_datetime(datasets[entity][column].dropna())
            if (values >= reference_limit).any():
                raise ValueError(
                    f"{entity}.{column} contains an event after "
                    f"{REFERENCE_DATE}."
                )

    order_registration_dates = orders[
        ["customer_id", "order_date"]
    ].merge(
        customers[["customer_id", "created_at"]],
        on="customer_id",
        validate="many_to_one",
    )
    if (
        order_registration_dates["created_at"]
        > order_registration_dates["order_date"]
    ).any():
        raise ValueError("An order predates its customer's registration.")

    shipment_order_dates = shipments[["order_id", "shipped_at"]].merge(
        orders[["order_id", "order_date"]],
        on="order_id",
        validate="one_to_one",
    )
    shipped = shipment_order_dates["shipped_at"].notna()
    if (
        shipment_order_dates.loc[shipped, "shipped_at"]
        < shipment_order_dates.loc[shipped, "order_date"]
    ).any():
        raise ValueError("A shipment predates its order.")

    delivered = shipments["delivered_at"].notna()
    if (
        shipments.loc[delivered, "delivered_at"]
        < shipments.loc[delivered, "shipped_at"]
    ).any():
        raise ValueError("A delivery predates its shipment.")

    review_delivery_dates = reviews.merge(
        shipments[["order_id", "delivered_at"]],
        on="order_id",
        validate="one_to_one",
    )
    if review_delivery_dates["delivered_at"].isna().any():
        raise ValueError("A review exists for an undelivered shipment.")
    if (
        review_delivery_dates["created_at"]
        < review_delivery_dates["delivered_at"]
    ).any():
        raise ValueError("A review predates its delivery.")


def _validate_output_paths(raw_output_dir: Path, processed_output_dir: Path) -> None:
    development_dirs = (raw_dir.resolve(), processed_dir.resolve())
    output_dirs = (raw_output_dir.resolve(), processed_output_dir.resolve())

    for output_dir in output_dirs:
        for development_dir in development_dirs:
            if (
                output_dir == development_dir
                or output_dir.is_relative_to(development_dir)
                or development_dir.is_relative_to(output_dir)
            ):
                raise ValueError(
                    "CI output directories must not overlap development "
                    "RAW or processed directories."
                )


def generate_ci_dataset(
    output_dir: Path = ci_data_dir,
) -> dict[str, pd.DataFrame]:
    """Generate and write the seven related CI entities under output_dir."""
    output_dir = Path(output_dir)
    raw_output_dir = output_dir / "raw"
    processed_output_dir = output_dir / "processed"
    _validate_output_paths(raw_output_dir, processed_output_dir)

    customers = generate_customers(
        number_customers=100,
        reference_date=REFERENCE_DATE,
        seed=42,
    )
    products = generate_products(
        number_products=20,
        seed=43,
    )
    orders = generate_orders(
        customers=customers,
        number_orders=1_000,
        reference_date=REFERENCE_DATE,
        seed=44,
    )

    orders.loc[orders["customer_id"] == 100, "customer_id"] = 99
    cancelled_for_customer_100 = orders["order_id"].isin([999, 1_000])
    orders.loc[cancelled_for_customer_100, "customer_id"] = 100
    orders.loc[cancelled_for_customer_100, "order_status"] = "cancelled"
    repeat_customer_orders = orders["order_id"].isin([1, 2])
    orders.loc[repeat_customer_orders, "customer_id"] = 1
    orders.loc[repeat_customer_orders, "order_status"] = "completed"

    first_order_dates = orders.groupby("customer_id")["order_date"].min()
    customers = customers.set_index("customer_id")
    created_at = pd.to_datetime(customers["created_at"])
    first_order_dates = first_order_dates.reindex(customers.index).fillna(
        pd.Timestamp(REFERENCE_DATE)
    )
    customers["created_at"] = created_at.where(
        created_at <= first_order_dates,
        first_order_dates,
    )
    customers = customers.reset_index()

    order_items = generate_order_items(
        orders=orders,
        products=products,
        seed=45,
    )
    payments = generate_payments(
        orders=orders,
        order_items=order_items,
        seed=46,
    )
    shipments = generate_shipments(
        orders=orders,
        customers=customers,
        seed=47,
    )
    shipments = apply_shipment_reference_date(
        shipments,
        REFERENCE_DATE,
    )
    reviews = generate_daily_reviews(
        shipments=shipments,
        reference_date=REFERENCE_DATE,
    )
    reviews.insert(0, "review_id", range(1, len(reviews) + 1))

    datasets = {
        "customers": customers,
        "products": products,
        "orders": orders,
        "order_items": order_items,
        "payments": payments,
        "shipments": shipments,
        "reviews": reviews,
    }
    _validate_dataset(datasets)

    raw_output_dir.mkdir(parents=True, exist_ok=True)
    processed_output_dir.mkdir(parents=True, exist_ok=True)

    for table in TABLES:
        parquet_path = raw_output_dir / f"{table}.parquet"
        csv_path = processed_output_dir / f"{table}.csv"
        save_parquet(datasets[table], parquet_path)
        parquet_to_csv(parquet_path, csv_path)
        LOGGER.info(
            "Generated CI entity %s: %s rows.",
            table,
            len(datasets[table]),
        )

    return datasets


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
    )
    generate_ci_dataset()


if __name__ == "__main__":
    main()
