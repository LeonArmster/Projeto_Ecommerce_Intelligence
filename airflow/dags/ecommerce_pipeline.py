
# =====================================================
# DAG do Airflow - E-Commerce Intelligence
# =====================================================
# Bibliotecas
import pendulum

from datetime import timedelta
from airflow.sdk import DAG, TaskGroup
from airflow.providers.standard.operators.bash import BashOperator


# ====================================================
# Pipeline environment
# ====================================================

PIPELINE_VENV = "/opt/airflow/pipeline-venv"

PYTHON = f"{PIPELINE_VENV}/bin/python"
DBT = f"{PIPELINE_VENV}/bin/dbt"

DBT_PROJECT_DIR = "/opt/airflow/dbt/ecommerce"
DBT_PROFILES_DIR = "/opt/airflow/dbt/profiles"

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
# DAG
# ====================================================

with DAG(
    dag_id="ecommerce_intelligence_pipeline",
    description="Incremental multi-warehouse E-commerce Intelligence pipeline",
    start_date=pendulum.datetime(
        2026, 10, 29, tz="America/Sao_Paulo"
    ),
    schedule="0 6 * * *",
    catchup=False,
    max_active_runs=1,
    default_args=default_args,
    tags=[
        "ecommerce",
        "analytics-engineering",
        "dbt",
        "postgresql",
        "databricks",
    ],
) as dag:

    # ------------------------------------------------
    # Shared data generation
    # ------------------------------------------------

    generate_data = BashOperator(
        task_id="generate_data",
        bash_command=(
            f"{PYTHON} -m "
            "ecommerce_intelligence.generator.generate_incremental"
        ),
        execution_timeout=timedelta(minutes=15),
    )

    # ------------------------------------------------
    # PostgreSQL pipeline
    # ------------------------------------------------

    with TaskGroup(group_id="postgresql") as postgresql:

        prepare_staging = BashOperator(
            task_id="prepare_staging",
            bash_command=(
                f"{PYTHON} -m "
                "ecommerce_intelligence.transform.prepare_staging"
            ),
        )

        load_raw = BashOperator(
            task_id="load_raw",
            bash_command=(
                f"{PYTHON} -m "
                "ecommerce_intelligence.load.load_upsert"
            ),
        )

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

        generate_business_brief = BashOperator(
            task_id="generate_business_brief",
            bash_command=(
                f"{PYTHON} -m "
                "ecommerce_intelligence.ai.business_brief"
            ),
            execution_timeout=timedelta(minutes=10),
        )

        (
            prepare_staging
            >> load_raw
            >> dbt_build_postgres
            >> generate_business_brief
        )

    # ------------------------------------------------
    # Databricks pipeline
    # ------------------------------------------------

    with TaskGroup(group_id="databricks") as databricks:

        upload_parquet = BashOperator(
            task_id="upload_parquet",
            bash_command=(
                f"{PYTHON} -m "
                "ecommerce_intelligence.databricks.ingestion"
            ),
            execution_timeout=timedelta(minutes=30),
        )

        merge_raw = BashOperator(
            task_id="merge_raw",
            bash_command=(
                f"{PYTHON} -m "
                "ecommerce_intelligence.databricks.merge_raw"
            ),
            execution_timeout=timedelta(minutes=30),
        )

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

        upload_parquet >> merge_raw >> dbt_build_databricks

    # ------------------------------------------------
    # Pipeline dependencies
    # ------------------------------------------------

    generate_data >> [postgresql, databricks]
