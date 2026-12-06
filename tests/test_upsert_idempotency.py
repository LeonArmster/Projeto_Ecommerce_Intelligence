import pytest

TEST_DATABASE = "ecommerce_test"


def test_upsert_idempotency(tmp_path, monkeypatch):
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")

    from ecommerce_intelligence.database.database_connection import db_connection
    from ecommerce_intelligence.config.config import pg_dbname
    from ecommerce_intelligence.load.upsert_database import upsert_table

    if pg_dbname != TEST_DATABASE:
        pytest.fail(
            "The UPSERT integration test only runs against "
            f"the isolated {TEST_DATABASE!r} database."
        )

    connection = db_connection()
    schema_created = False

    try:
        if connection.info.dbname != TEST_DATABASE:
            pytest.fail(
                "Refusing to run UPSERT integration test against "
                f"database {connection.info.dbname!r}."
            )

        with connection.cursor() as cursor:
            cursor.execute("SELECT to_regnamespace('raw');")
            if cursor.fetchone()[0] is not None:
                pytest.fail(
                    "The isolated test database already has a raw schema; "
                    "refusing to alter it."
                )
        connection.rollback()

        with connection.transaction():
            with connection.cursor() as cursor:
                cursor.execute("CREATE SCHEMA raw;")
                cursor.execute("""
                    CREATE TABLE raw.orders (
                        order_id BIGINT PRIMARY KEY,
                        customer_id BIGINT,
                        order_date TIMESTAMP,
                        order_status VARCHAR(30),
                        shipping_type VARCHAR(30)
                    );
                """)
        schema_created = True

        csv_path = tmp_path / "orders.csv"
        csv_path.write_text(
            "order_id|customer_id|order_date|order_status|shipping_type\n"
            "10001|20001|2025-01-01 10:00:00|pending|standard\n"
            "10002|20002|2025-01-02 11:00:00|completed|express\n",
            encoding="utf-8",
        )

        assert upsert_table(connection, "orders", csv_path) == 2
        assert upsert_table(connection, "orders", csv_path) == 0

        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT COUNT(*), COUNT(DISTINCT order_id)
                FROM raw.orders;
            """)
            assert cursor.fetchone() == (2, 2)
        connection.rollback()

        csv_path.write_text(
            "order_id|customer_id|order_date|order_status|shipping_type\n"
            "10001|20001|2025-01-01 10:00:00|shipped|standard\n"
            "10002|20002|2025-01-02 11:00:00|completed|express\n",
            encoding="utf-8",
        )

        assert upsert_table(connection, "orders", csv_path) == 1

        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT COUNT(*), COUNT(DISTINCT order_id)
                FROM raw.orders;
            """)
            assert cursor.fetchone() == (2, 2)

            cursor.execute("""
                SELECT order_status
                FROM raw.orders
                WHERE order_id = 10001;
            """)
            assert cursor.fetchone()[0] == "shipped"
    finally:
        try:
            if schema_created:
                if connection.info.dbname != TEST_DATABASE:
                    raise RuntimeError(
                        "Refusing cleanup outside the isolated test database."
                    )

                connection.rollback()
                with connection.transaction():
                    with connection.cursor() as cursor:
                        cursor.execute("DROP TABLE raw.orders;")
                        cursor.execute("DROP SCHEMA raw;")
        finally:
            connection.close()
