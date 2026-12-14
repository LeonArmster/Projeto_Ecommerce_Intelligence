"""Read monthly net sales from the validated dbt daily sales mart."""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal, TypedDict

from ecommerce_intelligence.database.database_connection import (
    db_readonly_connection,
    read_query,
)


@dataclass(frozen=True, order=True)
class SalesPeriod:
    year: int
    month: int

    def __post_init__(self) -> None:
        if type(self.year) is not int or not 1 <= self.year <= 9999:
            raise ValueError("year must be an integer between 1 and 9999.")
        if type(self.month) is not int or not 1 <= self.month <= 12:
            raise ValueError("month must be an integer between 1 and 12.")


class SalesResult(TypedDict):
    year: int
    month: int
    net_sales: str | None
    status: Literal["available", "no_data"]


def get_sales_by_periods(
    periods: Sequence[SalesPeriod],
) -> list[SalesResult]:
    """Fetch all requested periods in one read-only database query."""
    if any(not isinstance(period, SalesPeriod) for period in periods):
        raise TypeError("periods must contain only SalesPeriod values.")

    unique_periods = tuple(sorted(set(periods)))
    if not unique_periods:
        return []

    query = read_query("sales_by_period.sql")
    connection = db_readonly_connection()
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                query,
                (
                    [period.year for period in unique_periods],
                    [period.month for period in unique_periods],
                ),
            )
            rows = cursor.fetchall()
    finally:
        connection.close()

    results: list[SalesResult] = []
    seen_periods: set[SalesPeriod] = set()
    for year, month, source_days, missing_amount_days, net_sales in rows:
        period = SalesPeriod(year=year, month=month)
        if period not in unique_periods or period in seen_periods:
            raise ValueError("Sales query returned an unexpected period.")
        seen_periods.add(period)

        if source_days == 0:
            results.append(
                {
                    "year": year,
                    "month": month,
                    "net_sales": None,
                    "status": "no_data",
                }
            )
            continue

        if missing_amount_days or not isinstance(net_sales, Decimal):
            raise ValueError(
                f"Sales data is incomplete for {year:04d}-{month:02d}."
            )
        if not net_sales.is_finite() or net_sales < 0:
            raise ValueError(
                f"Sales amount is invalid for {year:04d}-{month:02d}."
            )

        results.append(
            {
                "year": year,
                "month": month,
                "net_sales": format(net_sales, "f"),
                "status": "available",
            }
        )

    if seen_periods != set(unique_periods):
        raise ValueError("Sales query omitted one or more requested periods.")

    return results
