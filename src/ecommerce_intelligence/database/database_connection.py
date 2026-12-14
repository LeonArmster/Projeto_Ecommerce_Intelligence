# ===============================================
# Conexao com o banco
# ===============================================
# Bibliotecas
import psycopg
from ecommerce_intelligence.config.config import (
    pg_dbname,
    pg_host,
    pg_password,
    pg_port,
    pg_readonly_password,
    pg_readonly_user,
    pg_user,
    sql_dir,
)


def db_connection() -> psycopg.Connection:
    """
    Carrega a conexão do banco de dados
    """
    return psycopg.connect(
        host=pg_host,
        port=pg_port,
        dbname=pg_dbname,
        user=pg_user,
        password=pg_password
    )


def db_readonly_connection() -> psycopg.Connection:
    """Open a PostgreSQL connection using only the dedicated reader role."""
    settings = {
        "POSTGRES_HOST": pg_host,
        "POSTGRES_PORT": pg_port,
        "POSTGRES_DB": pg_dbname,
        "POSTGRES_READONLY_USER": pg_readonly_user,
        "POSTGRES_READONLY_PASSWORD": pg_readonly_password,
    }
    missing = [name for name, value in settings.items() if not value]
    if missing:
        raise RuntimeError(
            "Missing required read-only database settings: "
            + ", ".join(missing)
        )

    connection = psycopg.connect(
        host=pg_host,
        port=pg_port,
        dbname=pg_dbname,
        user=pg_readonly_user,
        password=pg_readonly_password,
        options="-c default_transaction_read_only=on",
    )
    try:
        with connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION READ ONLY;")
    except Exception:
        connection.close()
        raise

    return connection


def read_query(file_name:str) -> str:
    """
    Carrega uma query SQL armazenada em arquivo.
    """
    with open(sql_dir/file_name, mode='r', encoding='utf-8') as file:
        query = file.read()

    return query


def execute_sql(
    connection,
    file_name: str,
    fetch_one: bool = False,
):
    """
    Executa um arquivo SQL utilizando uma
    conexão PostgreSQL existente.
    """

    query = read_query(file_name)

    with connection.cursor() as cursor:
        cursor.execute(query)

        if fetch_one:
            return cursor.fetchone()

        return cursor.rowcount
