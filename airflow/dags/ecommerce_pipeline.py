# ====================================================
# E-commerce Intelligence - Multi-platform Pipeline
# ====================================================

import pendulum

from datetime import timedelta

from airflow.sdk import DAG, TaskGroup, Param
from airflow.providers.standard.operators.bash import BashOperator
from airflow.providers.standard.operators.python import ShortCircuitOperator


# ====================================================
# Environment configuration
# ====================================================

PIPELINE_VENV = "/opt/airflow/pipeline-venv"

PYTHON = f"{PIPELINE_VENV}/bin/python"
DBT = f"{PIPELINE_VENV}/bin/dbt"

DBT_PROJECT_DIR = "/opt/airflow/dbt/ecommerce"
DBT_PROFILES_DIR = "/opt/airflow/dbt/profiles"


# ====================================================
# dbt reference date
# ====================================================

REFERENCE_DATE = (
    "{{ data_interval_end.in_timezone('America/Sao_Paulo')"
    ".to_date_string() }}"
)

DBT_VARS = (
    '{"customer_reference_date": "' + REFERENCE_DATE + '", '
    '"logistics_reference_date": "' + REFERENCE_DATE + '"}'
)


# ====================================================
# Default arguments
# ====================================================

default_args = {
    "retries": 2,
    "retry_delay": timedelta(minutes=2),
}


# ====================================================
# Azure execution control
# ====================================================

def should_run_azure(**context) -> bool:
    """Determine whether the Azure pipeline should execute."""

    return context["params"]["enable_azure"]


# ====================================================
# DAG definition
# ====================================================

with DAG(
    dag_id="ecommerce_intelligence_pipeline",
    description=(
        "Incremental multi-platform E-commerce Intelligence "
        "pipeline with PostgreSQL, Databricks and Azure"
    ),
    start_date=pendulum.datetime(
        2026,
        10,
        29,
        tz="America/Sao_Paulo",
    ),
    schedule="0 6 * * *",
    catchup=False,
    max_active_runs=1,
    default_args=default_args,
    params={
        "enable_azure": Param(
            False,
            type="boolean",
            description=(
                "Enable Azure ingestion, Data Factory execution "
                "and data reconciliation."
            ),
        ),
    },
    tags=[
        "ecommerce",
        "analytics-engineering",
        "data-engineering",
        "dbt",
        "postgresql",
        "databricks",
        "azure",
    ],
) as dag:

    # ====================================================
    # Incremental data generation
    # ====================================================

    generate_data = BashOperator(
        task_id="generate_data",
        bash_command=(
            f"{PYTHON} -m "
            "ecommerce_intelligence.generator.generate_incremental"
        ),
        execution_timeout=timedelta(minutes=15),
    )

    # ====================================================
    # PostgreSQL Pipeline
    # ====================================================

    with TaskGroup(group_id="postgresql") as postgresql:

        # Prepare CSV staging files
        prepare_staging = BashOperator(
            task_id="prepare_staging",
            bash_command=(
                f"{PYTHON} -m "
                "ecommerce_intelligence.transform.prepare_staging"
            ),
        )

        # Incremental load into PostgreSQL
        load_raw = BashOperator(
            task_id="load_raw",
            bash_command=(
                f"{PYTHON} -m "
                "ecommerce_intelligence.load.load_upsert"
            ),
        )

        # Build and test dbt models
        dbt_build_postgres = BashOperator(
            task_id="dbt_build",
            bash_command=(
                f"{DBT} build "
                f"--project-dir {DBT_PROJECT_DIR} "
                f"--profiles-dir {DBT_PROFILES_DIR} "
                "--target dev "
                "--target-path target/postgres "
                "--log-path /opt/airflow/logs/dbt/postgres "
                f"--vars '{DBT_VARS}'"
            ),
            execution_timeout=timedelta(minutes=30),
        )

        # Generate AI business insights
        generate_business_brief = BashOperator(
            task_id="generate_business_brief",
            bash_command=(
                f"{PYTHON} -m "
                "ecommerce_intelligence.ai.business_brief"
            ),
            execution_timeout=timedelta(minutes=10),
        )

        # PostgreSQL dependencies
        (
            prepare_staging
            >> load_raw
            >> dbt_build_postgres
            >> generate_business_brief
        )

    # ====================================================
    # Databricks Pipeline
    # ====================================================

    with TaskGroup(group_id="databricks") as databricks:

        # Upload Parquet files to Unity Catalog Volume
        upload_parquet_databricks = BashOperator(
            task_id="upload_parquet",
            bash_command=(
                f"{PYTHON} -m "
                "ecommerce_intelligence.databricks.ingestion"
            ),
            execution_timeout=timedelta(minutes=30),
        )

        # Incremental Delta Lake MERGE
        merge_raw = BashOperator(
            task_id="merge_raw",
            bash_command=(
                f"{PYTHON} -m "
                "ecommerce_intelligence.databricks.merge_raw"
            ),
            execution_timeout=timedelta(minutes=30),
        )

        # Build and test dbt models
        dbt_build_databricks = BashOperator(
            task_id="dbt_build",
            bash_command=(
                f"{DBT} build "
                f"--project-dir {DBT_PROJECT_DIR} "
                f"--profiles-dir {DBT_PROFILES_DIR} "
                "--target databricks "
                "--target-path target/databricks "
                "--log-path /opt/airflow/logs/dbt/databricks "
                f"--vars '{DBT_VARS}'"
            ),
            execution_timeout=timedelta(minutes=30),
        )

        # Databricks dependencies
        (
            upload_parquet_databricks
            >> merge_raw
            >> dbt_build_databricks
        )

    # ====================================================
    # Azure Pipeline
    # ====================================================

    with TaskGroup(group_id="azure") as azure:

        # FinOps - Optional Azure execution
        check_azure_enabled = ShortCircuitOperator(
            task_id="check_enabled",
            python_callable=should_run_azure,
        )

        # Upload Parquet files to ADLS Gen2
        upload_parquet_azure = BashOperator(
            task_id="upload_parquet",
            bash_command=(
                f"{PYTHON} -m "
                "ecommerce_intelligence.azure.ingestion"
            ),
            execution_timeout=timedelta(minutes=30),
        )

        # Execute and monitor Azure Data Factory
        run_adf_pipeline = BashOperator(
            task_id="run_adf_pipeline",
            bash_command=(
                f"{PYTHON} -m "
                "ecommerce_intelligence.azure.run_pipeline"
            ),
            execution_timeout=timedelta(minutes=30),
            retries=0,
        )

        # Data Quality Gate
        reconcile_azure = BashOperator(
            task_id="reconciliation",
            bash_command=(
                f"{PYTHON} -m "
                "ecommerce_intelligence.azure.reconciliation"
            ),
            execution_timeout=timedelta(minutes=5),
        )

        # Azure dependencies
        (
            check_azure_enabled
            >> upload_parquet_azure
            >> run_adf_pipeline
            >> reconcile_azure
        )

    # ====================================================
    # Global pipeline dependencies
    # ====================================================

    generate_data >> [postgresql, databricks, azure]
