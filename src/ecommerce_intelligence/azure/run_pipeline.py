import os
import time
import logging

from ecommerce_intelligence.azure.datafactory import (
    get_datafactory_client,
)

logger = logging.getLogger(__name__)


def run_pipeline(
    files: list[str] | None = None,
    poll_interval: int = 10,
    timeout: int = 900,
) -> str:
    """Execute an Azure Data Factory pipeline and monitor its status."""

    resource_group = os.environ["AZURE_RESOURCE_GROUP"]
    factory_name = os.environ["AZURE_DATA_FACTORY_NAME"]
    pipeline_name = os.environ["AZURE_DATA_FACTORY_PIPELINE"]

    client = get_datafactory_client()

    parameters = {"files": files} if files is not None else {}

    logger.info("Starting ADF pipeline: %s", pipeline_name)

    response = client.pipelines.create_run(
        resource_group_name=resource_group,
        factory_name=factory_name,
        pipeline_name=pipeline_name,
        parameters=parameters,
    )

    run_id = response.run_id

    logger.info("Pipeline run ID: %s", run_id)

    start_time = time.monotonic()

    while True:

        pipeline_run = client.pipeline_runs.get(
            resource_group_name=resource_group,
            factory_name=factory_name,
            run_id=run_id,
        )

        status = pipeline_run.status
        elapsed = time.monotonic() - start_time

        logger.info(
            "Pipeline status: %s | Elapsed: %.1f seconds",
            status,
            elapsed,
        )

        if status == "Succeeded":
            logger.info("ADF pipeline completed successfully.")
            return run_id

        if status in ("Failed", "Cancelled"):
            raise RuntimeError(
                f"ADF pipeline {status}: {pipeline_run.message}"
            )

        if elapsed >= timeout:
            raise TimeoutError(
                f"ADF pipeline monitoring timed out. Run ID: {run_id}"
            )

        time.sleep(poll_interval)


def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
    )

    logging.getLogger("azure").setLevel(logging.WARNING)

    run_pipeline()


if __name__ == "__main__":
    main()
