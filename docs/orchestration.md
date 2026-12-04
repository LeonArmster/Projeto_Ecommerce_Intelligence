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
    A --> I[azure.check_enabled]
    I --> J[azure.upload_parquet]
    J --> K[azure.run_adf_pipeline]
    K --> L[azure.reconciliation]
```

One generation task produces shared Parquet files. The three TaskGroups can execute in parallel. Azure uses a ShortCircuitOperator and the boolean enable_azure parameter (default false). Each dbt build includes snapshots, models and configured tests, with separate target and log paths. Both receive reference dates derived from the same data interval end. AI runs after PostgreSQL dbt succeeds; it does not depend on the Databricks branch.

The Docker image uses Airflow 3.1.3 with Python 3.12 and an isolated pipeline virtual environment at /opt/airflow/pipeline-venv. Bootstrap both warehouses before enabling the DAG. See [portability](portability.md).

## Execution and replay

An observed eight-task manual run completed in 4m 33s and reached 1,035,000 orders per warehouse. To replay an unchanged dataset, clear the relevant ingestion task and its downstream tasks in the same run, without clearing generate_data. Ensure no concurrent or later run has replaced the shared files. This is not a historical backfill mechanism.

## Azure execution and FinOps

Enable Azure explicitly in the manual trigger configuration with `{"enable_azure": true}`. The default scheduled run skips upload, ADF and reconciliation. Azure data remains at the last enabled run; storage costs may continue. The ADF task has no automatic retries to avoid duplicate remote submissions. A monitoring timeout does not cancel the remote run; inspect its run ID before retrying.

Observed final runs: enabled 12/12 successful tasks in 3m 31s; disabled nine successful and three skipped in 4m. Reconciliation took 3.01s for seven entities and 6,880,803 rows per layer. These are observations, not benchmarks. The same-day generator replay produced no new orders or updates in the tested state. See [Azure integration](azure.md).

## Observability

Airflow captures task status, retries, duration and Python stdout logs. dbt captures model, snapshot and test results. Delta history exposes MERGE operation metrics; PostgreSQL load logs expose UPSERT results. PostgreSQL also persists AI execution metadata and validated output. No additional observability infrastructure is required for this milestone.

The previous [DAG screenshot](images/complete_dag.png) is historical and does not depict the current TaskGroups.
