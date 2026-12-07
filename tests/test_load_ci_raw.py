import pytest

TEST_DATABASE = "ecommerce_test"


def test_ci_raw_loader_rejects_non_test_configuration(monkeypatch):
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")

    from ecommerce_intelligence.load import load_ci_raw

    monkeypatch.setattr(load_ci_raw, "pg_dbname", "ecommerce")

    def unexpected_connection():
        pytest.fail("The loader must reject the database before connecting.")

    monkeypatch.setattr(load_ci_raw, "db_connection", unexpected_connection)

    with pytest.raises(RuntimeError, match=TEST_DATABASE):
        load_ci_raw.main()


def test_ci_raw_loader_refuses_existing_schema_and_loads_fixture(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")

    from ecommerce_intelligence.config.config import pg_dbname
    from ecommerce_intelligence.database.database_connection import db_connection
    from ecommerce_intelligence.generator.generate_ci import generate_ci_dataset
    from ecommerce_intelligence.load import load_ci_raw

    if pg_dbname != TEST_DATABASE:
        pytest.fail(
            "The CI RAW bootstrap test only runs against "
            f"the isolated {TEST_DATABASE!r} database."
        )

    connection = db_connection()
    schema_created = False

    try:
        if connection.info.dbname != TEST_DATABASE:
            pytest.fail(
                "Refusing to run the CI RAW bootstrap test against "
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
                    CREATE TABLE raw.sentinel (
                        value TEXT PRIMARY KEY
                    );
                """)
                cursor.execute(
                    "INSERT INTO raw.sentinel (value) VALUES ('preserve');"
                )
        schema_created = True

        with pytest.raises(RuntimeError, match="already has a raw schema"):
            load_ci_raw.main()

        with connection.cursor() as cursor:
            cursor.execute("SELECT value FROM raw.sentinel;")
            assert cursor.fetchall() == [("preserve",)]
        connection.rollback()

        with connection.transaction():
            with connection.cursor() as cursor:
                cursor.execute("DROP TABLE raw.sentinel;")
                cursor.execute("DROP SCHEMA raw;")
        schema_created = False

        ci_output = tmp_path / "ci"
        dataset = generate_ci_dataset(ci_output)
        monkeypatch.setattr(
            load_ci_raw,
            "ci_processed_dir",
            ci_output / "processed",
        )
        schema_created = True
        load_ci_raw.main()

        expected_counts = {
            name: len(data)
            for name, data in dataset.items()
        }
        for table, expected_count in expected_counts.items():
            with connection.cursor() as cursor:
                cursor.execute(f"SELECT COUNT(*) FROM raw.{table};")
                assert cursor.fetchone()[0] == expected_count
        connection.rollback()

        integrity_queries = [
            """
            SELECT COUNT(*)
            FROM raw.orders o
            LEFT JOIN raw.customers c USING (customer_id)
            WHERE c.customer_id IS NULL;
            """,
            """
            SELECT COUNT(*)
            FROM raw.order_items i
            LEFT JOIN raw.orders o USING (order_id)
            WHERE o.order_id IS NULL;
            """,
            """
            SELECT COUNT(*)
            FROM raw.order_items i
            LEFT JOIN raw.products p USING (product_id)
            WHERE p.product_id IS NULL;
            """,
            """
            SELECT COUNT(*)
            FROM raw.payments p
            LEFT JOIN raw.orders o USING (order_id)
            WHERE o.order_id IS NULL;
            """,
            """
            SELECT COUNT(*)
            FROM raw.shipments s
            LEFT JOIN raw.orders o USING (order_id)
            WHERE o.order_id IS NULL OR o.order_status = 'cancelled';
            """,
            """
            SELECT COUNT(*)
            FROM raw.reviews r
            LEFT JOIN raw.shipments s USING (order_id)
            WHERE s.order_id IS NULL OR s.delivered_at IS NULL;
            """,
        ]
        for query in integrity_queries:
            with connection.cursor() as cursor:
                cursor.execute(query)
                assert cursor.fetchone()[0] == 0
        connection.rollback()

        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT COUNT(*)
                FROM raw.orders
                WHERE customer_id = 1
                  AND order_status = 'completed';
            """)
            assert cursor.fetchone()[0] >= 2

            cursor.execute("""
                SELECT COUNT(*)
                FROM raw.orders
                WHERE customer_id = 100
                  AND order_status = 'completed';
            """)
            assert cursor.fetchone()[0] == 0

            cursor.execute("""
                SELECT COUNT(*)
                FROM raw.shipments
                WHERE delivered_at > estimated_delivery_date;
            """)
            assert cursor.fetchone()[0] > 0

            cursor.execute("""
                SELECT COUNT(DISTINCT date_trunc('month', order_date))
                FROM raw.orders;
            """)
            assert cursor.fetchone()[0] > 1
        connection.rollback()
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
                        cursor.execute("DROP SCHEMA raw CASCADE;")
        finally:
            connection.close()
