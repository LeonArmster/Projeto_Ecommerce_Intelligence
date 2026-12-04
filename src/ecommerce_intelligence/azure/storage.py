import logging
import os
from pathlib import Path

from azure.storage.filedatalake import DataLakeFileClient
from azure.storage.filedatalake import (
    DataLakeServiceClient,
    FileSystemClient,
)

from ecommerce_intelligence.azure.connection import connect_azure

logger = logging.getLogger(__name__)


def get_storage_client() -> DataLakeServiceClient:
    """Create an authenticated Azure Data Lake service client."""

    account_name = os.environ["AZURE_STORAGE_ACCOUNT"]

    account_url = (
        f"https://{account_name}.dfs.core.windows.net"
    )

    logger.info(
        "Initializing Azure Data Lake client: %s",
        account_name,
    )

    return DataLakeServiceClient(
        account_url=account_url,
        credential=connect_azure(),
    )


def get_file_system_client() -> FileSystemClient:
    """Return the client for the configured file system."""

    file_system_name = os.environ["AZURE_STORAGE_FILE_SYSTEM"]

    storage_client = get_storage_client()

    logger.info(
        "Initializing file system client: %s",
        file_system_name,
    )

    return storage_client.get_file_system_client(
        file_system=file_system_name,
    )



def upload_parquet(
    file_system_client: FileSystemClient,
    local_path: Path,
) -> DataLakeFileClient:
    """Upload a local Parquet file to Azure Data Lake."""

    if not local_path.is_file():
        raise FileNotFoundError(local_path)

    if local_path.suffix.lower() != ".parquet":
        raise ValueError(
            f"Invalid file format: {local_path}"
        )

    file_client = file_system_client.get_file_client(
        local_path.name
    )

    logger.info("Uploading file: %s", local_path.name)

    with local_path.open("rb") as file:
        file_client.upload_data(
            file,
            overwrite=True,
        )

    logger.info(
        "Upload completed: %s",
        local_path.name,
    )

    return file_client
