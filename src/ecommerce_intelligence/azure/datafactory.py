import os
import logging

from azure.mgmt.datafactory import DataFactoryManagementClient

from ecommerce_intelligence.azure.connection import connect_azure

logger = logging.getLogger(__name__)


def get_datafactory_client() -> DataFactoryManagementClient:
    """Create an Azure Data Factory management client."""

    subscription_id = os.environ["AZURE_SUBSCRIPTION_ID"]

    logger.info("Initializing Azure Data Factory client.")

    return DataFactoryManagementClient(
        credential=connect_azure(),
        subscription_id=subscription_id,
    )
