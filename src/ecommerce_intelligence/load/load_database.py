# ============================================
# Orquestrador de Carga
# ============================================
# Bibliotecas
import logging
from pathlib import Path

from ecommerce_intelligence.database.database_connection import read_query


logger = logging.getLogger(__name__)


def truncate_table(
    connection,
    table_name: str,
) -> None:

    query = read_query("truncate_table.sql").format(table_name=table_name)

    logger.info("Executando TRUNCATE raw.%s",table_name)

    with connection.cursor() as cursor:
        cursor.execute(query)




def copy_table(
    connection,
    table_name: str,
    file_path: str | Path,
) -> None:
    path = Path(file_path)

    if not path.is_file():
        raise FileNotFoundError(f"Arquivo não encontrado: {path}")

    query = read_query("copy_data.sql").format(table_name=table_name)

    logger.info("Executando COPY %s -> raw.%s", path, table_name)

    with connection.cursor() as cursor:
        with cursor.copy(query) as copy:
            with path.open("rb") as file:
                while chunk := file.read(1024 * 1024):
                    copy.write(chunk)
