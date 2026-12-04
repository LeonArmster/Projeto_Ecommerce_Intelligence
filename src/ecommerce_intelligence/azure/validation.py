
import logging

from ecommerce_intelligence.config.config import raw_dir
from ecommerce_intelligence.azure.ingestion import ENTITIES
from ecommerce_intelligence.azure.storage import (
    get_file_system_client,
)

logger = logging.getLogger(__name__)


def main() -> None:
    """Validate local Parquet files against Azure RAW files."""

    logger.info("Starting Azure Data Lake validation.")

    # Resolve the raw data directory
    source_dir = raw_dir.resolve()

    if not source_dir.is_dir():
        raise FileNotFoundError(
            f"Raw data directory not found: {source_dir}"
        )

    # Identify expected files
    expected_files = {
        f"{entity}.parquet"
        for entity in ENTITIES
    }

    # Validate local files and retrieve their sizes
    local_files = {}

    for name in sorted(expected_files):

        local_path = source_dir / name

        if not local_path.is_file():
            raise FileNotFoundError(local_path)

        local_files[name] = local_path.stat().st_size

    # Retrieve Azure files and their sizes
    with get_file_system_client() as file_system_client:

        remote_files = {
            path.name: path.content_length
            for path in file_system_client.get_paths()
            if not path.is_directory
        }

    # Identify missing and unexpected files
    missing_files = expected_files - remote_files.keys()
    unexpected_files = remote_files.keys() - expected_files

    errors = []

    if missing_files:
        errors.append(
            f"Missing files: {sorted(missing_files)}"
        )

    if unexpected_files:
        errors.append(
            f"Unexpected files: {sorted(unexpected_files)}"
        )

    # Compare local and remote file sizes
    for name, local_size in sorted(local_files.items()):

        if name not in remote_files:
            continue

        remote_size = remote_files[name]

        if local_size != remote_size:
            errors.append(
                f"{name}: local={local_size}, "
                f"remote={remote_size}"
            )

        else:
            logger.info(
                "PASS | %s | Local: %d bytes | Azure: %d bytes",
                name,
                local_size,
                remote_size,
            )

    # Fail validation if inconsistencies are found
    if errors:

        for error in errors:
            logger.error(error)

        raise RuntimeError(
            "Azure Data Lake validation failed."
        )

    logger.info(
        "Validation completed | Files: %d | Bytes: %d",
        len(local_files),
        sum(local_files.values()),
    )


if __name__ == "__main__":

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
    )

    logging.getLogger("azure").setLevel(logging.WARNING)

    main()
