from urllib.parse import urlparse
import psycopg
from psycopg.rows import dict_row
from langgraph.checkpoint.postgres import PostgresSaver
from app.core.config import get_settings

settings = get_settings()

_conn = None
_checkpointer = None


def get_database_url() -> str:
    database_url = settings.database_url
    if not database_url:
        raise ValueError("DATABASE_URL environment variable is not set")

    if "sslmode" not in database_url:
        host = urlparse(database_url).hostname
        mode = "disable" if host in ("localhost", "127.0.0.1") else "require"
        separator = "&" if "?" in database_url else "?"
        database_url += f"{separator}sslmode={mode}"
    return database_url


def get_connection() -> psycopg.Connection:
    global _conn
    if _conn is None or _conn.closed:
        _conn = psycopg.connect(
            get_database_url(), autocommit=True, row_factory=dict_row
        )
    return _conn


def get_checkpointer() -> PostgresSaver:
    global _checkpointer
    if _checkpointer is None or get_connection() is not _checkpointer.conn:
        _checkpointer = PostgresSaver(get_connection())
        _checkpointer.setup()
    return _checkpointer
