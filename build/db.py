"""Database access for the MVP build.

Every script goes through get_conn() so the schema search_path is set in
exactly one place. Mirrors the parent project's phase1/ingest/common.py
pattern: one helper, autocommit, no per-script connection strings.
"""

from __future__ import annotations

import psycopg

from config import DATABASE_URL, SCHEMA


def get_conn() -> psycopg.Connection:
    """Connect with search_path pinned to the mvp schema.

    public stays on the path so the MVP can read the parent project's mined
    corpus (raw_mentions et al.) for source S4 and the Phase 5 accuracy
    sample — read-only, and never written to.
    """
    conn = psycopg.connect(DATABASE_URL, autocommit=True)
    conn.execute(f"SET search_path TO {SCHEMA}, public")
    return conn


def schema_exists(conn: psycopg.Connection) -> bool:
    return conn.execute(
        "SELECT EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = %s)",
        (SCHEMA,),
    ).fetchone()[0]


def table_names(conn: psycopg.Connection) -> list[str]:
    return [
        r[0] for r in conn.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = %s ORDER BY 1",
            (SCHEMA,),
        ).fetchall()
    ]


def record_check(conn: psycopg.Connection, phase: str, name: str,
                 passed: bool, detail: str | None = None) -> None:
    """Persist a verification result. A regression should be visible in the
    table, not only in whatever terminal happened to run it."""
    conn.execute(
        "INSERT INTO phase_check (phase, check_name, passed, detail) "
        "VALUES (%s, %s, %s, %s)",
        (phase, name, passed, detail),
    )
