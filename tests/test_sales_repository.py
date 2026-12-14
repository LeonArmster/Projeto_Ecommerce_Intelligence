from decimal import Decimal

import pytest

from ecommerce_intelligence.ai import sales_repository
from ecommerce_intelligence.ai.sales_repository import SalesPeriod
from ecommerce_intelligence.database import database_connection


class FakeCursor:
    def __init__(self, rows=None, error=None):
        self.rows = rows or []
        self.error = error
        self.query = None
        self.params = None
        self.execute_count = 0

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, query, params=None):
        self.execute_count += 1
        self.query = query
        self.params = params
        if self.error:
            raise self.error

    def fetchall(self):
        return self.rows


class FakeConnection:
    def __init__(self, cursor):
        self._cursor = cursor
        self.closed = False

    def cursor(self):
        return self._cursor

    def close(self):
        self.closed = True


def test_repository_batches_unique_periods_and_preserves_decimal_precision(
    monkeypatch,
):
    cursor = FakeCursor(
        rows=[
            (2024, 9, 2, 0, Decimal("10.1250")),
            (2024, 10, 0, 0, None),
            (2025, 1, 1, 0, Decimal("0.0000")),
        ]
    )
    connection = FakeConnection(cursor)
    monkeypatch.setattr(sales_repository, "read_query", lambda _name: "query")
    monkeypatch.setattr(
        sales_repository,
        "db_readonly_connection",
        lambda: connection,
    )

    results = sales_repository.get_sales_by_periods(
        [
            SalesPeriod(2025, 1),
            SalesPeriod(2024, 9),
            SalesPeriod(2024, 10),
            SalesPeriod(2024, 9),
        ]
    )

    assert results == [
        {
            "year": 2024,
            "month": 9,
            "net_sales": "10.1250",
            "status": "available",
        },
        {
            "year": 2024,
            "month": 10,
            "net_sales": None,
            "status": "no_data",
        },
        {
            "year": 2025,
            "month": 1,
            "net_sales": "0.0000",
            "status": "available",
        },
    ]
    assert cursor.query == "query"
    assert cursor.params == ([2024, 2024, 2025], [9, 10, 1])
    assert cursor.execute_count == 1
    assert connection.closed


def test_empty_period_list_does_not_open_a_connection(monkeypatch):
    monkeypatch.setattr(
        sales_repository,
        "db_readonly_connection",
        lambda: pytest.fail("No periods should not connect."),
    )

    assert sales_repository.get_sales_by_periods([]) == []


def test_incomplete_amount_is_not_returned_as_partial_sales(monkeypatch):
    cursor = FakeCursor(
        rows=[(2024, 9, 2, 1, Decimal("10.00"))]
    )
    connection = FakeConnection(cursor)
    monkeypatch.setattr(sales_repository, "read_query", lambda _name: "query")
    monkeypatch.setattr(
        sales_repository,
        "db_readonly_connection",
        lambda: connection,
    )

    with pytest.raises(ValueError, match="incomplete"):
        sales_repository.get_sales_by_periods([SalesPeriod(2024, 9)])

    assert connection.closed


def test_database_errors_propagate_and_connection_is_closed(monkeypatch):
    error = RuntimeError("database unavailable")
    cursor = FakeCursor(error=error)
    connection = FakeConnection(cursor)
    monkeypatch.setattr(sales_repository, "read_query", lambda _name: "query")
    monkeypatch.setattr(
        sales_repository,
        "db_readonly_connection",
        lambda: connection,
    )

    with pytest.raises(RuntimeError, match="database unavailable"):
        sales_repository.get_sales_by_periods([SalesPeriod(2024, 9)])

    assert connection.closed


def test_readonly_connection_requires_dedicated_credentials_without_fallback(
    monkeypatch,
):
    monkeypatch.setattr(database_connection, "pg_host", "localhost")
    monkeypatch.setattr(database_connection, "pg_port", "5432")
    monkeypatch.setattr(database_connection, "pg_dbname", "ecommerce")
    monkeypatch.setattr(database_connection, "pg_user", "writer")
    monkeypatch.setattr(database_connection, "pg_password", "writer-secret")
    monkeypatch.setattr(database_connection, "pg_readonly_user", None)
    monkeypatch.setattr(database_connection, "pg_readonly_password", None)
    monkeypatch.setattr(
        database_connection.psycopg,
        "connect",
        lambda **_kwargs: pytest.fail("Must not use writer credentials."),
    )

    with pytest.raises(RuntimeError, match="POSTGRES_READONLY_USER"):
        database_connection.db_readonly_connection()


def test_readonly_connection_uses_reader_credentials_and_readonly_transaction(
    monkeypatch,
):
    cursor = FakeCursor()
    connection = FakeConnection(cursor)
    connect_args = {}
    monkeypatch.setattr(database_connection, "pg_host", "localhost")
    monkeypatch.setattr(database_connection, "pg_port", "5432")
    monkeypatch.setattr(database_connection, "pg_dbname", "ecommerce")
    monkeypatch.setattr(database_connection, "pg_readonly_user", "reader")
    monkeypatch.setattr(
        database_connection,
        "pg_readonly_password",
        "reader-secret",
    )
    monkeypatch.setattr(
        database_connection.psycopg,
        "connect",
        lambda **kwargs: connect_args.update(kwargs) or connection,
    )

    assert database_connection.db_readonly_connection() is connection
    assert connect_args == {
        "host": "localhost",
        "port": "5432",
        "dbname": "ecommerce",
        "user": "reader",
        "password": "reader-secret",
        "options": "-c default_transaction_read_only=on",
    }
    assert cursor.query == "SET TRANSACTION READ ONLY;"
