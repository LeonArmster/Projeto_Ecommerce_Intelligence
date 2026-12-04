import os
import logging

from azure.identity import (
    AzureCliCredential,
    ClientSecretCredential,
)
from azure.core.credentials import TokenCredential

logger = logging.getLogger(__name__)


def connect_azure() -> TokenCredential:
    """Create an Azure credential based on the authentication mode."""

    auth_mode = os.getenv("AZURE_AUTH_MODE", "cli").strip().lower()

    if auth_mode == "cli":
        logger.info("Initializing Azure CLI credential.")

        return AzureCliCredential()

    if auth_mode == "service_principal":
        logger.info("Initializing Azure Service Principal credential.")

        return ClientSecretCredential(
            tenant_id=os.environ["AZURE_TENANT_ID"],
            client_id=os.environ["AZURE_CLIENT_ID"],
            client_secret=os.environ["AZURE_CLIENT_SECRET"],
        )

    raise ValueError(
        f"Unsupported Azure authentication mode: {auth_mode}"
    )
