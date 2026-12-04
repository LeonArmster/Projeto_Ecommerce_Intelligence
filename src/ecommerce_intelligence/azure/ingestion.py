
import logging
from time import perf_counter

from ecommerce_intelligence.config.config import raw_dir
from ecommerce_intelligence.azure.storage import (
    get_file_system_client,
    upload_parquet,
)

logger = logging.getLogger(__name__)

ENTITIES = (
    "customers",
    "products",
    "orders",
    "order_items",
    "payments",
    "shipments",
    "reviews",
)


def main() -> None:
    start_time = perf_counter()

    logger.info("Starting Azure Data Lake ingestion.")

    # Resolve the raw data directory
    source_dir = raw_dir.resolve()

    logger.info("Source directory: %s", source_dir)

    # Validate source directory
    if not source_dir.is_dir():
        raise FileNotFoundError(
            f"Raw data directory not found: {source_dir}"
        )

    # Prepare expected files
    files = [
        source_dir / f"{entity}.parquet"
        for entity in ENTITIES
    ]

    # Validate all files before starting uploads
    missing_files = [
        file for file in files
        if not file.is_file()
    ]

    if missing_files:
        raise FileNotFoundError(
            "Missing Parquet files:\n"
            + "\n".join(str(file) for file in missing_files)
        )

    logger.info(
        "Parquet files validated | Files: %d",
        len(files),
    )

    total_size = 0

    # Initialize Azure Data Lake client
    with get_file_system_client() as file_system_client:

        for file in files:
            file_start = perf_counter()
            file_size = file.stat().st_size

            logger.info("Uploading file: %s", file.name)

            upload_parquet(
                file_system_client=file_system_client,
                local_path=file,
            )

            total_size += file_size

            logger.info(
                "File: %s | Size: %.2f MiB | Time: %.2fs",
                file.name,
                file_size / (1024 ** 2),
                perf_counter() - file_start,
            )

    logger.info(
        "Azure ingestion completed | Files: %d | "
        "Total size: %.2f MiB | Time: %.2fs",
        len(files),
        total_size / (1024 ** 2),
        perf_counter() - start_time,
    )


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
    )

    logging.getLogger("azure").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)

    main()
