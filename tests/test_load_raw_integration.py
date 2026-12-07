import pytest

TEST_DATABASE = "ecommerce_test"


def test_raw_loader_copies_data_and_rolls_back_failed_copy(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")

    import psycopg

    from ecommerce_intelligence.config.config import pg_dbname
    from ecommerce_intelligence.database.database_connection import db_connection
    from ecommerce_intelligence.load import load_raw

    if pg_dbname != TEST_DATABASE:
        pytest.fail(
            "The RAW loader integration test only runs against "
            f"the isolated {TEST_DATABASE!r} database."
        )

    connection = db_connection()
    schema_created = False

    try:
        if connection.info.dbname != TEST_DATABASE:
            pytest.fail(
                "Refusing to run the RAW loader integration test against "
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
                    CREATE TABLE raw.products (
                        product_id BIGINT PRIMARY KEY,
                        category VARCHAR(50),
                        brand VARCHAR(100),
                        base_price NUMERIC(12, 2),
                        weight_kg NUMERIC(10, 3)
                    );
                """)
        schema_created = True

        monkeypatch.setattr(load_raw, "tables", ["products"])
        monkeypatch.setattr(load_raw, "processed_dir", tmp_path)

        csv_path = tmp_path / "products.csv"
        csv_path.write_text(
            "product_id|category|brand|base_price|weight_kg\n"
            "1|beauty|São|10.50|0.250\n"
            "2||Generic|20.00|0.500\n",
            encoding="utf-8",
        )

        load_raw.main()

        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT category, brand
                FROM raw.products
                ORDER BY product_id;
            """)
            assert cursor.fetchall() == [
                ("beauty", "São"),
                (None, "Generic"),
            ]
        connection.rollback()

        with connection.transaction():
            with connection.cursor() as cursor:
                cursor.execute("TRUNCATE raw.products;")
                cursor.execute("""
                    INSERT INTO raw.products (
                        product_id,
                        category,
                        brand,
                        base_price,
                        weight_kg
                    )
                    VALUES (99, 'books', 'Existing', 5.00, 0.100);
                """)

        csv_path.write_text(
            "product_id|category|brand|base_price|weight_kg\n"
            "3|books|Valid|15.00|0.200\n"
            "invalid|books|Invalid|25.00|0.300\n",
            encoding="utf-8",
        )

        with pytest.raises(psycopg.errors.InvalidTextRepresentation):
            load_raw.main()

        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT product_id, brand
                FROM raw.products
                ORDER BY product_id;
            """)
            assert cursor.fetchall() == [(99, "Existing")]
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
                        cursor.execute("DROP TABLE raw.products;")
                        cursor.execute("DROP SCHEMA raw;")
        finally:
            connection.close()
