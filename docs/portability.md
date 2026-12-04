# Cross-warehouse portability

## Shared data and ingestion

Both warehouses consume the same synthetic Parquet dataset. PostgreSQL uses CSV staging, COPY and UPSERT; Databricks uploads Parquet to `/Volumes/ecommerce/raw/landing/` and uses Delta MERGE for orders, order items, payments, shipments and reviews. Customers and products are initialized during bootstrap.

Databricks rejected nanosecond timestamps with PARQUET_TYPE_ILLEGAL. All generator writes use PyArrow coerce_timestamps="us" and allow_truncated_timestamps=False. Existing files require migration; preserve backups and do not independently regenerate datasets for reconciliation.

## dbt portability

One project supports targets dev (PostgreSQL) and databricks. Prefer shared SQL and adapter dispatch for engine-specific behavior.

| Macro | Responsibility |
|---|---|
| calendar_attributes | ISO calendar and month labels |
| date_key | Numeric date keys |
| date_spine | Date series generation |
| days_between | Calendar day differences |
| elapsed_days | Fractional elapsed days |
| record_hash | Warehouse-specific change detection |

Explicit decimal casts stabilize monetary calculations and avoid floating-point hash churn. Hashes are warehouse-local, not a cross-engine equality contract. Both targets receive the same customer and logistics reference dates from Airflow.

## Configuration and bootstrap

Configure DATABRICKS_HOST (hostname without scheme), DATABRICKS_HTTP_PATH, DATABRICKS_WAREHOUSE_ID and DATABRICKS_TOKEN in the ignored .env file. The Python SDK supports PAT and local CLI profile authentication; the current dbt target uses PAT. Never commit credentials. Create the ecommerce catalog, raw schema and landing managed volume with appropriate permissions before ingestion.

After preparing a shared dataset, load environment variables securely and run:

```bash
uv run --env-file .env python -m ecommerce_intelligence.databricks.ingestion
uv run --env-file .env python -m ecommerce_intelligence.databricks.load_raw
uv run --env-file .env dbt build --project-dir dbt/ecommerce --profiles-dir dbt/profiles --target databricks
```

On Windows Git Bash, exclude DATABRICKS_HTTP_PATH from MSYS environment conversion when exporting it. The Docker pipeline uses an isolated virtual environment for dbt and ingestion dependencies.

## Validation evidence

- Both targets passed 231 dbt nodes (24 models, 2 snapshots, 205 tests) before the final average-order-value restoration.
- 27 aggregate metrics agreed to two decimal places at 1,033,000 orders; this is not row-level or exact-precision equivalence.
- A subsequent eight-task Airflow run completed in 4m 33s, reaching 1,035,000 orders in each warehouse.
- Reprocessing was reported successful; detailed metrics for that final replay were not independently inspected. Earlier unchanged Delta MERGE runs affected zero rows.

## Limitations and next steps

Full Parquet snapshots are uploaded even for small increments. MERGE does not propagate source deletions, and transactions are per table rather than atomic across warehouses. Historical snapshots may differ because of initialization timing. AI and dashboard consumption remain on PostgreSQL. Azure ADLS Gen2 and ADF form a separate optional storage branch, not a dbt target. Azure SQL was deferred due to provisioning restrictions. BigQuery compatibility and cloud cost comparisons are pending. See [Azure integration](azure.md). Timings are observations, not benchmarks.
