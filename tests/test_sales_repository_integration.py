import os
import secrets
import subprocess
from decimal import Decimal
from pathlib import Path

import psycopg
import pytest
from psycopg import sql

from ecommerce_intelligence.ai.sales_repository import (
    SalesPeriod,
    get_sales_by_periods,
)
from ecommerce_intelligence.database import database_connection


TEST_DATABASE = "ecommerce_test"
TEST_SCHEMA = "analytics_marts"
TEST_ROLE = "ecommerce_sales_reader"
PROVISIONING_SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "sql"
    / "provision_sales_agent_readonly.sql"
)


def _integration_settings() -> dict[str, str] | None:
    if os.getenv("RUN_SALES_POSTGRES_INTEGRATION") != "1":
        pytest.skip("Set RUN_SALES_POSTGRES_INTEGRATION=1 to opt in.")
    if os.getenv("SALES_TEST_ISOLATED") != "1":
        pytest.fail("Refusing database changes without SALES_TEST_ISOLATED=1.")

    settings = {
        "host": os.getenv("SALES_TEST_HOST", ""),
        "port": os.getenv("SALES_TEST_PORT", ""),
        "database": os.getenv("SALES_TEST_DATABASE", ""),
        "admin_user": os.getenv("SALES_TEST_ADMIN_USER", ""),
        "admin_password": os.getenv("SALES_TEST_ADMIN_PASSWORD", ""),
    }
    missing = [key for key, value in settings.items() if not value]
    if missing:
        pytest.fail(
            "Missing isolated PostgreSQL integration settings: "
            + ", ".join(missing)
        )
    if settings["database"] != TEST_DATABASE:
        pytest.fail(f"Refusing database {settings['database']!r}.")
    if settings["host"] not in {"localhost", "127.0.0.1", "::1"}:
        pytest.fail("The isolated integration database must be on loopback.")
    return settings


def _run_provisioner(
    settings: dict[str, str],
    *,
    target_db: str | None = None,
    include_target_db: bool = True,
) -> subprocess.CompletedProcess[str]:
    container = os.getenv("SALES_TEST_PSQL_CONTAINER")
    if container:
        command = [
            "docker",
            "exec",
            "-i",
            container,
            "psql",
            "-X",
            "-w",
            "-U",
            settings["admin_user"],
            "-d",
            settings["database"],
        ]
    else:
        command = [
            os.getenv("SALES_TEST_PSQL", "psql"),
            "-X",
            "-w",
            "-h",
            settings["host"],
            "-p",
            settings["port"],
            "-U",
            settings["admin_user"],
            "-d",
            settings["database"],
        ]

    if include_target_db:
        command.extend(["-v", f"target_db={target_db or ''}"])
    command.extend(["-f", "-"])

    env = os.environ.copy()
    if not container:
        env["PGPASSWORD"] = settings["admin_password"]
    return subprocess.run(
        command,
        input=PROVISIONING_SCRIPT.read_text(encoding="utf-8"),
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def test_sales_repository_uses_isolated_postgres_and_denies_writes(
    monkeypatch,
):
    settings = _integration_settings()
    admin = psycopg.connect(
        host=settings["host"],
        port=settings["port"],
        dbname=settings["database"],
        user=settings["admin_user"],
        password=settings["admin_password"],
    )
    schema_created = False
    role_created = False
    membership_role_created = False
    application_role_created = False
    reader_password = secrets.token_urlsafe(24)
    reader_connection = None
    direct_reader_connection = None

    try:
        with admin.cursor() as cursor:
            cursor.execute("SHOW server_version_num;")
            server_version = int(cursor.fetchone()[0])
            if not 170000 <= server_version < 180000:
                pytest.fail("The isolated integration database must be PostgreSQL 17.")
            if admin.info.dbname != TEST_DATABASE:
                pytest.fail("Refusing to modify a non-test database.")
            cursor.execute("SELECT to_regnamespace(%s);", (TEST_SCHEMA,))
            if cursor.fetchone()[0] is not None:
                pytest.fail("Refusing to replace an existing analytics_marts schema.")
            cursor.execute(
                "SELECT 1 FROM pg_roles WHERE rolname = %s;",
                (TEST_ROLE,),
            )
            if cursor.fetchone() is not None:
                pytest.fail("Refusing to reuse an existing reader role.")
        admin.rollback()

        for result in (
            _run_provisioner(settings, include_target_db=False),
            _run_provisioner(settings, target_db=""),
            _run_provisioner(settings, target_db="not_the_test_database"),
        ):
            assert result.returncode != 0
            assert "ecommerce_sales_reader" not in result.stdout

        # A failure after CREATE ROLE must roll the role creation back.
        result = _run_provisioner(settings, target_db=TEST_DATABASE)
        assert result.returncode != 0
        with admin.cursor() as cursor:
            cursor.execute(
                "SELECT 1 FROM pg_roles WHERE rolname = %s;",
                (TEST_ROLE,),
            )
            assert cursor.fetchone() is None
        admin.rollback()

        with admin.transaction():
            with admin.cursor() as cursor:
                cursor.execute(sql.SQL("CREATE SCHEMA {}").format(
                    sql.Identifier(TEST_SCHEMA)
                ))
                cursor.execute("""
                    CREATE TABLE analytics_marts.fct_daily_sales (
                        order_date date NOT NULL,
                        net_amount numeric(18, 4)
                    );
                """)
                cursor.execute("""
                    CREATE TABLE analytics_marts.other_daily_sales (
                        metric numeric(18, 4)
                    );
                """)
                cursor.execute(
                    "CREATE ROLE sales_agent_application_probe NOLOGIN;"
                )
                application_role_created = True
                cursor.execute(
                    "GRANT SELECT ON analytics_marts.other_daily_sales "
                    "TO sales_agent_application_probe;"
                )
                cursor.executemany(
                    """
                    INSERT INTO analytics_marts.fct_daily_sales
                        (order_date, net_amount)
                    VALUES (%s, %s);
                    """,
                    [
                        ("2024-09-01", Decimal("10.1250")),
                        ("2024-09-15", Decimal("0.0000")),
                        ("2024-10-01", Decimal("0.0000")),
                        ("2025-01-01", Decimal("20.2500")),
                    ],
                )
        schema_created = True

        result = _run_provisioner(settings, target_db=TEST_DATABASE)
        assert result.returncode == 0, result.stderr or result.stdout
        role_created = True
        with admin.transaction():
            with admin.cursor() as cursor:
                cursor.execute(
                    sql.SQL("ALTER ROLE {} PASSWORD {}").format(
                        sql.Identifier(TEST_ROLE),
                        sql.Literal(reader_password),
                    )
                )
                cursor.execute(
                    sql.SQL("GRANT SELECT ON TABLE {}.other_daily_sales TO {}").format(
                        sql.Identifier(TEST_SCHEMA),
                        sql.Identifier(TEST_ROLE),
                    )
                )
                cursor.execute(
                    sql.SQL(
                        "GRANT SELECT (metric) ON TABLE {}.other_daily_sales TO {}"
                    ).format(
                        sql.Identifier(TEST_SCHEMA),
                        sql.Identifier(TEST_ROLE),
                    )
                )

        # Repeated provisioning is safe, retains the password, and removes
        # direct grants to the reader on other tables in the mart schema.
        result = _run_provisioner(settings, target_db=TEST_DATABASE)
        assert result.returncode == 0, result.stderr or result.stdout

        with admin.cursor() as cursor:
            cursor.execute(
                """
                SELECT rolcanlogin, rolsuper, rolcreatedb, rolcreaterole,
                       rolinherit, rolreplication, rolbypassrls
                FROM pg_roles
                WHERE rolname = %s;
                """,
                (TEST_ROLE,),
            )
            assert cursor.fetchone() == (True, False, False, False, False, False, False)
            cursor.execute(
                """
                SELECT has_table_privilege(
                    'sales_agent_application_probe',
                    'analytics_marts.other_daily_sales',
                    'SELECT'
                );
                """
            )
            assert cursor.fetchone() == (True,)
        admin.rollback()

        # The provisioner must reject rather than silently harden a
        # privileged pre-existing reader role.
        with admin.transaction():
            with admin.cursor() as cursor:
                cursor.execute(
                    sql.SQL("ALTER ROLE {} CREATEDB").format(
                        sql.Identifier(TEST_ROLE)
                    )
                )
        result = _run_provisioner(settings, target_db=TEST_DATABASE)
        assert result.returncode != 0
        with admin.cursor() as cursor:
            cursor.execute(
                "SELECT rolcreatedb FROM pg_roles WHERE rolname = %s;",
                (TEST_ROLE,),
            )
            assert cursor.fetchone() == (True,)
        admin.rollback()
        with admin.transaction():
            with admin.cursor() as cursor:
                cursor.execute(
                    sql.SQL("ALTER ROLE {} NOCREATEDB").format(
                        sql.Identifier(TEST_ROLE)
                    )
                )

        with admin.transaction():
            with admin.cursor() as cursor:
                cursor.execute(
                    "CREATE ROLE sales_agent_membership_probe NOLOGIN;"
                )
                membership_role_created = True
                cursor.execute(
                    "GRANT sales_agent_membership_probe TO ecommerce_sales_reader;"
                )
        result = _run_provisioner(settings, target_db=TEST_DATABASE)
        assert result.returncode != 0
        with admin.transaction():
            with admin.cursor() as cursor:
                cursor.execute(
                    "REVOKE sales_agent_membership_probe FROM ecommerce_sales_reader;"
                )
                cursor.execute("DROP ROLE sales_agent_membership_probe;")
        membership_role_created = False

        with admin.transaction():
            with admin.cursor() as cursor:
                cursor.execute(
                    "ALTER SCHEMA analytics_marts OWNER TO ecommerce_sales_reader;"
                )
        result = _run_provisioner(settings, target_db=TEST_DATABASE)
        assert result.returncode != 0
        with admin.transaction():
            with admin.cursor() as cursor:
                cursor.execute(
                    "ALTER SCHEMA analytics_marts OWNER TO CURRENT_USER;"
                )

        result = _run_provisioner(settings, target_db=TEST_DATABASE)
        assert result.returncode == 0, result.stderr or result.stdout

        monkeypatch.setattr(database_connection, "pg_host", settings["host"])
        monkeypatch.setattr(database_connection, "pg_port", settings["port"])
        monkeypatch.setattr(
            database_connection,
            "pg_dbname",
            settings["database"],
        )
        monkeypatch.setattr(
            database_connection,
            "pg_readonly_user",
            TEST_ROLE,
        )
        monkeypatch.setattr(
            database_connection,
            "pg_readonly_password",
            reader_password,
        )

        results = get_sales_by_periods(
            [
                SalesPeriod(2024, 9),
                SalesPeriod(2024, 10),
                SalesPeriod(2024, 11),
                SalesPeriod(2025, 1),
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
                "net_sales": "0.0000",
                "status": "available",
            },
            {
                "year": 2024,
                "month": 11,
                "net_sales": None,
                "status": "no_data",
            },
            {
                "year": 2025,
                "month": 1,
                "net_sales": "20.2500",
                "status": "available",
            },
        ]

        reader_connection = database_connection.db_readonly_connection()
        with reader_connection.cursor() as cursor:
            with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
                cursor.execute(
                    "INSERT INTO analytics_marts.fct_daily_sales "
                    "(order_date, net_amount) VALUES ('2025-02-01', 1);"
                )
        reader_connection.rollback()
        reader_connection.close()
        reader_connection = None

        direct_reader_connection = psycopg.connect(
            host=settings["host"],
            port=settings["port"],
            dbname=settings["database"],
            user=TEST_ROLE,
            password=reader_password,
        )
        with direct_reader_connection.cursor() as cursor:
            cursor.execute("SELECT net_amount FROM analytics_marts.fct_daily_sales;")
            assert len(cursor.fetchall()) == 4
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                cursor.execute(
                    "SELECT * FROM analytics_marts.other_daily_sales;"
                )
            direct_reader_connection.rollback()
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                cursor.execute(
                    "UPDATE analytics_marts.fct_daily_sales "
                    "SET net_amount = 1 WHERE order_date = '2024-09-01';"
                )
        direct_reader_connection.rollback()
        direct_reader_connection.close()
        direct_reader_connection = None
    finally:
        if reader_connection is not None:
            reader_connection.close()
        if direct_reader_connection is not None:
            direct_reader_connection.close()
        if schema_created or role_created:
            admin.rollback()
            with admin.transaction():
                with admin.cursor() as cursor:
                    if schema_created:
                        cursor.execute(
                            "ALTER SCHEMA analytics_marts OWNER TO CURRENT_USER;"
                        )
                        cursor.execute(
                            sql.SQL("DROP SCHEMA {} CASCADE").format(
                                sql.Identifier(TEST_SCHEMA)
                            )
                        )
                    if membership_role_created:
                        cursor.execute(
                            "REVOKE sales_agent_membership_probe "
                            "FROM ecommerce_sales_reader;"
                        )
                        cursor.execute(
                            "DROP ROLE IF EXISTS sales_agent_membership_probe;"
                        )
                    if application_role_created:
                        cursor.execute(
                            "DROP ROLE IF EXISTS sales_agent_application_probe;"
                        )
                    if role_created:
                        cursor.execute(
                            sql.SQL(
                                "REVOKE ALL PRIVILEGES ON DATABASE {} FROM {}"
                            ).format(
                                sql.Identifier(TEST_DATABASE),
                                sql.Identifier(TEST_ROLE),
                            )
                        )
                        cursor.execute(
                            sql.SQL("DROP ROLE {}").format(
                                sql.Identifier(TEST_ROLE)
                            )
                        )
        admin.close()
