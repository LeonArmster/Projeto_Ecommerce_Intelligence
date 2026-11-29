
import os
import logging

from databricks.sdk import WorkspaceClient

logger = logging.getLogger(__name__)


def connect_databricks(
    profile: str | None = None,
) -> WorkspaceClient:
    """Create an authenticated Databricks workspace client."""

    token = os.getenv("DATABRICKS_TOKEN")
    host = os.getenv("DATABRICKS_HOST")

    if token:
        if not host:
            raise ValueError("DATABRICKS_HOST is required for PAT authentication.")

        logger.info("Initializing Databricks client using PAT authentication.")

        return WorkspaceClient(
            host=f"https://{host.removeprefix('https://')}",
            token=token,
            auth_type="pat",
        )

    profile = profile or os.getenv("DATABRICKS_PROFILE") or "ecommerce"

    logger.info(
        "Initializing Databricks client using profile: %s",
        profile,
    )

    return WorkspaceClient(profile=profile)
