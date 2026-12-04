import os
import logging
from pathlib import Path

import pyarrow.parquet as pq
from pyarrow.fs import AzureFileSystem

logger = logging.getLogger(__name__)

RAW_DIR = Path(__file__).resolve().parents[3] / "data" / "raw"

ENTITIES = (
    "customers",
    "products",
    "orders",
    "order_items",
    "payments",
    "shipments",
    "reviews",
)


def get_arrow_filesystem() -> AzureFileSystem:
    """Initialize the PyArrow Azure filesystem."""

    return AzureFileSystem(
        account_name=os.environ["AZURE_STORAGE_ACCOUNT"],
        tenant_id=os.environ["AZURE_TENANT_ID"],
        client_id=os.environ["AZURE_CLIENT_ID"],
        client_secret=os.environ["AZURE_CLIENT_SECRET"],
    )


def reconcile() -> None:
    """Compare local, RAW and PROCESSED Parquet metadata."""

    filesystem = get_arrow_filesystem()

    total_rows = {
        "local": 0,
        "raw": 0,
        "processed": 0,
    }

    failures = []

    for entity in ENTITIES:

        filename = f"{entity}.parquet"

        # Local metadata
        local = pq.read_metadata(
            RAW_DIR / filename
        )

        # Azure RAW metadata
        raw = pq.read_metadata(
            f"raw/{filename}",
            filesystem=filesystem,
        )

        # Azure PROCESSED metadata
        processed = pq.read_metadata(
            f"processed/{filename}",
            filesystem=filesystem,
        )

        # Row reconciliation
        rows_match = (
            local.num_rows
            == raw.num_rows
            == processed.num_rows
        )

        # Logical Arrow schemas
        local_schema = local.schema.to_arrow_schema()
        raw_schema = raw.schema.to_arrow_schema()
        processed_schema = processed.schema.to_arrow_schema()

        schemas_match = (
            local_schema.equals(
                raw_schema,
                check_metadata=False,
            )
            and local_schema.equals(
                processed_schema,
                check_metadata=False,
            )
        )

        total_rows["local"] += local.num_rows
        total_rows["raw"] += raw.num_rows
        total_rows["processed"] += processed.num_rows

        logger.info(
            "%s | Local: %s | RAW: %s | PROCESSED: %s "
            "| Rows: %s | Schema: %s",
            entity,
            f"{local.num_rows:,}",
            f"{raw.num_rows:,}",
            f"{processed.num_rows:,}",
            "OK" if rows_match else "MISMATCH",
            "OK" if schemas_match else "MISMATCH",
        )

        if not schemas_match:
            logger.warning(
                "%s | Local schema:\n%s",
                entity,
                local_schema,
            )

            logger.warning(
                "%s | RAW schema:\n%s",
                entity,
                raw_schema,
            )

            logger.warning(
                "%s | PROCESSED schema:\n%s",
                entity,
                processed_schema,
            )

        if not rows_match or not schemas_match:
            failures.append(entity)

    logger.info(
        "Total rows | Local: %s | RAW: %s | PROCESSED: %s",
        f"{total_rows['local']:,}",
        f"{total_rows['raw']:,}",
        f"{total_rows['processed']:,}",
    )

    if failures:
        raise RuntimeError(
            f"Reconciliation failed: {', '.join(failures)}"
        )

    logger.info("Azure reconciliation completed successfully.")


def main() -> None:

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
    )

    reconcile()


if __name__ == "__main__":
    main()
