"""Bootstrap RAW data only for an isolated CI database."""

import logging

from ecommerce_intelligence.config.config import ci_processed_dir, pg_dbname
from ecommerce_intelligence.database.database_connection import (
    db_connection,
    read_query,
)
from ecommerce_intelligence.load.load_raw import load_raw_tables


LOGGER = logging.getLogger(__name__)
TEST_DATABASE = "ecommerce_test"


def main() -> None:
    """Create and populate RAW only in a fresh ecommerce_test database."""
    if pg_dbname != TEST_DATABASE:
        raise RuntimeError(
            "CI RAW bootstrap requires POSTGRES_DB="
            f"{TEST_DATABASE!r}; refusing to connect."
        )

    connection = db_connection()

    try:
        if connection.info.dbname != TEST_DATABASE:
            raise RuntimeError(
                "Refusing CI RAW bootstrap against connected database "
                f"{connection.info.dbname!r}."
            )

        with connection.cursor() as cursor:
            cursor.execute("SELECT to_regnamespace('raw');")
            if cursor.fetchone()[0] is not None:
                raise RuntimeError(
                    "The CI database already has a raw schema; "
                    "refusing to overwrite it."
                )
        connection.rollback()

        with connection.cursor() as cursor:
            cursor.execute(read_query("create_raw_tables.sql"))

        LOGGER.info("Created RAW schema in isolated %s database.", TEST_DATABASE)
        load_raw_tables(connection, ci_processed_dir)
    except Exception:
        connection.rollback()
        LOGGER.exception("Isolated CI RAW bootstrap failed.")
        raise
    finally:
        connection.close()


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
    )
    main()
