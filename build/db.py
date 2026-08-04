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

    search_path is sent in the STARTUP packet (`options`), not only as a
    separate `SET`. Against a plain Postgres the two are equivalent. Against
    a transaction-mode connection pooler — Neon's pooled endpoint, PgBouncer,
    Supabase's 6543 port — they are not: this connection is autocommit, so
    every statement is its own transaction and may land on a different backend
    than the `SET` did. The `SET` would silently stop applying and every
    unqualified table name would fail to resolve.

    The `SET` stays as well. It is harmless when `options` already did the
    job, and it keeps working if a caller ever hands us a connection string
    that overrides `options` for its own reasons.
    """
    import urllib.parse
    parsed = urllib.parse.urlsplit(DATABASE_URL)
    
    query = urllib.parse.parse_qs(parsed.query)
    existing_opts = query.get("options", [""])[0]
    
    opt = f"-c search_path={SCHEMA},public"
    
    # Neon's PgBouncer routes based on the endpoint ID. If the client passes
    # the `options` startup parameter, Neon requires the endpoint ID to be
    # explicitly included in it, otherwise it drops the connection.
    host = parsed.hostname or ""
    if "neon.tech" in host and host.startswith("ep-") and "endpoint=" not in existing_opts:
        endpoint = host.split(".")[0].replace("-pooler", "")
        opt = f"endpoint={endpoint} {opt}"
        
    if existing_opts:
        opt = f"{existing_opts} {opt}"
        
    conn = psycopg.connect(
        DATABASE_URL,
        autocommit=True,
        options=opt,
    )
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
