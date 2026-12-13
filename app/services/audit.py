from psycopg.types.json import Jsonb
from app.core.database import get_connection


def init_db() -> None:
    get_connection().execute(
        """CREATE TABLE IF NOT EXISTS query_audit (
            id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            question TEXT NOT NULL,
            source_used TEXT NOT NULL,
            trace JSONB NOT NULL
        )"""
    )


def write_audit(question: str, source_used: str, trace: list[str]) -> None:
    get_connection().execute(
        "INSERT INTO query_audit (question, source_used, trace) VALUES (%s, %s, %s)",
        (question, source_used, Jsonb(trace)),
    )
