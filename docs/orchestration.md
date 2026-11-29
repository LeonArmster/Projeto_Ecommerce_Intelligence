# Airflow Orchestration and Observability

The ecommerce_intelligence_pipeline DAG runs daily at 06:00 America/Sao_Paulo, with catchup disabled, max_active_runs=1 and two retries with a two-minute delay.

```mermaid
flowchart TD
    A[generate_data] --> B[postgresql.prepare_staging]
    A --> F[databricks.upload_parquet]
    B --> C[postgresql.load_raw]
    C --> D[postgresql.dbt_build]
    D --> E[postgresql.generate_business_brief]
    F --> G[databricks.merge_raw]
    G --> H[databricks.dbt_build]
```

One generation task produces shared Parquet files. The two TaskGroups can execute in parallel. Each dbt build includes snapshots, models and configured tests, with separate target and log paths. Both receive reference dates derived from the same data interval end. AI runs after PostgreSQL dbt succeeds; it does not depend on the Databricks branch.

The Docker image uses Airflow 3.1.3 with Python 3.12 and an isolated pipeline virtual environment at /opt/airflow/pipeline-venv. Bootstrap both warehouses before enabling the DAG. See [portability](portability.md).

## Execution and replay

An observed eight-task manual run completed in 4m 33s and reached 1,035,000 orders per warehouse. To replay an unchanged dataset, clear the relevant ingestion task and its downstream tasks in the same run, without clearing generate_data. Ensure no concurrent or later run has replaced the shared files. This is not a historical backfill mechanism.

## Observability

Airflow captures task status, retries, duration and Python stdout logs. dbt captures model, snapshot and test results. Delta history exposes MERGE operation metrics; PostgreSQL load logs expose UPSERT results. PostgreSQL also persists AI execution metadata and validated output. No additional observability infrastructure is required for this milestone.

The previous [DAG screenshot](images/complete_dag.png) is historical and does not depict the current TaskGroups.
