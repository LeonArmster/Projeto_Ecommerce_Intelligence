# Azure integration

Azure is an optional storage and orchestration branch. PostgreSQL and Databricks remain the two dbt targets.

## Provisioning

Create an ADLS Gen2 storage account with hierarchical namespace enabled, RAW and PROCESSED containers named `raw` and `processed`, and an Azure Data Factory V2 instance. The tested development setup uses Brazil South, Hot LRS storage, HTTPS, disabled anonymous access and disabled shared-key access.

Enable the factory system-assigned managed identity and grant Storage Blob Data Contributor on the storage account. Create a separate service principal for Airflow, with Storage Blob Data Contributor on the storage account and Data Factory Contributor on the factory. These are resource-scoped development roles, not a strict least-privilege production design.

The JSON definitions in [azure/adf](../azure/adf) are reference definitions, not a complete automated deployment. Replace the storage URL placeholder and configure the linked service to use the factory managed identity. Publish the linked service, datasets and pipeline. The pipeline sequentially copies seven Parquet files from raw to processed using a parameterized ForEach and Snappy Parquet output.

## Configuration

Populate the ignored .env using .env.example. Required Azure settings:

- AZURE_SUBSCRIPTION_ID, AZURE_RESOURCE_GROUP, AZURE_LOCATION
- AZURE_STORAGE_ACCOUNT, AZURE_STORAGE_FILE_SYSTEM (raw)
- AZURE_DATA_FACTORY_NAME, AZURE_DATA_FACTORY_PIPELINE (pl_copy_raw_to_processed)
- AZURE_TENANT_ID, AZURE_CLIENT_ID, AZURE_CLIENT_SECRET
- AZURE_AUTH_MODE (cli or service_principal)

Local SDK operations support Azure CLI authentication after az login or service principal authentication. Docker explicitly uses service_principal. PyArrow reconciliation requires service principal credentials regardless of SDK authentication mode. Never commit credentials; rotate exposed credentials.

## Execution

After preparing the shared Parquet dataset, install dependencies with uv sync. These commands perform cloud operations and may incur charges:

```bash
uv run --env-file .env python -m ecommerce_intelligence.azure.ingestion
uv run --env-file .env python -m ecommerce_intelligence.azure.validation
uv run --env-file .env python -m ecommerce_intelligence.azure.run_pipeline
uv run --env-file .env python -m ecommerce_intelligence.azure.reconciliation
```

The auxiliary validation compares file names and byte sizes between local and RAW; it is not a content checksum. The DAG uses reconciliation after ADF succeeds, comparing row counts and logical Arrow schemas from Parquet metadata, ignoring schema metadata. A mismatch fails the task. This does not establish row-level equality or uniqueness.

## FinOps and operational limits

Azure is disabled by default in Airflow. Set enable_azure to true when manually triggering the DAG to enable upload, ADF and reconciliation. Disabled runs do not refresh Azure; storage and other existing resource costs may continue. Configure budgets and alerts, review actual billing and trial expiry, and avoid unnecessary cloud runs. Budgets are not hard spending caps. Full snapshots are overwritten even when no new orders exist. Soft-deleted data may incur storage costs.

ADF polling times out after 900 seconds by default; timeout does not cancel the remote run. Automatic retries are disabled for the ADF submission task. Inspect the remote run before retrying manually. The development configuration uses public endpoints and resource-scoped identities; private networking and production hardening are deferred.

## Evidence

Final enabled run on 2026-12-03: 12/12 successful tasks in 3m31s. Disabled run: nine successful, three skipped, 4m. Reconciliation: 7/7 entities, 6,880,803 rows per layer, matching logical schemas, 3.01s. Orders: 1,040,000. Same-day generation produced no new records or pending-state updates. Timings are observations, not benchmarks.

Azure SQL provisioning was blocked by region/free-offer restrictions and is deferred. No Azure SQL database or third dbt target is claimed.

## Static analytics documentation

Azure Static Web Apps is a separate hosting integration, independent of the optional Airflow Azure data branch. The development resource `swa-ecomint-docs-dev` uses the Free hosting plan.

- [GitHub Pages — dbt Docs](https://leonarmster.github.io/Projeto_Ecommerce_Intelligence/)
- [Azure Static Web Apps — dbt Docs](https://black-plant-02ac5790f.8.azurestaticapps.net)

Provision a Static Web App with deployment source Other and the Free plan. Store its deployment token as the GitHub Actions repository secret `AZURE_STATIC_WEB_APPS_API_TOKEN`; rotate exposed tokens. The existing dbt Docs workflow publishes the same validated files to both destinations, with `skip_app_build` and `skip_api_build` enabled. No Azure warehouse, ADF run or service principal is required for documentation deployment. See [publication architecture](dbt.md#automated-documentation-publication).

The public site is for synthetic portfolio metadata only. Corporate deployments require separate authorization, access controls and security review. Review Azure billing and hosting quotas; the Free hosting plan does not make unrelated Azure resources free.
