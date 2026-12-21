from importlib import resources

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from .config import Settings


def create_pool(settings: Settings) -> ConnectionPool:
    pool = ConnectionPool(
        settings.database_url,
        min_size=1,
        max_size=10,
        kwargs={"row_factory": dict_row},
        # Managed databases drop idle connections; replace dead ones instead of failing.
        check=ConnectionPool.check_connection,
        open=True,
    )
    pool.wait(timeout=30)
    return pool


def apply_schema(pool: ConnectionPool) -> None:
    sql = resources.files("ocr_center").joinpath("schema.sql").read_text()
    with pool.connection() as conn:
        # Serialise concurrent startups (several workers / replicas).
        conn.execute("SELECT pg_advisory_lock(80910001)")
        try:
            conn.execute(sql)
        finally:
            conn.execute("SELECT pg_advisory_unlock(80910001)")
