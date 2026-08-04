"""Phase 0 — apply the MVP schema.

Creates the `mvp` schema inside the parent project's existing Postgres
container, ensures pgvector is available, and applies schema.sql. Idempotent:
re-running is safe and never drops.

    python setup_db.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import psycopg

import config
from db import get_conn, table_names

SCHEMA_SQL = Path(__file__).resolve().parent / "schema.sql"
EXPECTED_TABLES = {"leaf", "product", "leaf_embedding", "phase_check"}


def main() -> int:
    print("MVP Phase 0 — schema setup")
    print(config.summary())
    print()

    try:
        raw = psycopg.connect(config.DATABASE_URL, autocommit=True)
    except Exception as exc:
        print(f"  FAIL  cannot reach Postgres: {exc}")
        print("        Is the Docker container running? "
              "`docker ps --filter name=discovery-engine-pg`")
        return 1

    with raw:
        # pgvector must exist before leaf_embedding's VECTOR(384) column.
        # The parent project already runs it, but assert rather than assume —
        # the native Windows installer does not ship it, which is why that
        # project moved to Docker in the first place.
        avail = raw.execute(
            "SELECT default_version FROM pg_available_extensions WHERE name = 'vector'"
        ).fetchone()
        if not avail:
            print("  FAIL  pgvector is not available in this Postgres instance.")
            print("        leaf_embedding requires VECTOR(384). Use the pgvector "
                  "Docker image rather than a native install.")
            return 1

        raw.execute("CREATE EXTENSION IF NOT EXISTS vector")
        ver = raw.execute(
            "SELECT extversion FROM pg_extension WHERE extname = 'vector'"
        ).fetchone()[0]
        print(f"  ok    pgvector {ver}")

        # Trigram matching is tier 3 of the resolution cascade (resolve.py).
        # It became load-bearing after Phase 0 measured embedding similarity
        # on transliterated Hindi at 0.22 against a 0.17 noise floor.
        raw.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
        tver = raw.execute(
            "SELECT extversion FROM pg_extension WHERE extname = 'pg_trgm'"
        ).fetchone()[0]
        print(f"  ok    pg_trgm {tver}")

        raw.execute(f"CREATE SCHEMA IF NOT EXISTS {config.SCHEMA}")
        print(f"  ok    schema {config.SCHEMA!r} present")

    # Apply DDL with search_path set, so unqualified CREATEs land in mvp.
    with get_conn() as conn:
        conn.execute(SCHEMA_SQL.read_text(encoding="utf-8"))

        found = set(table_names(conn))
        missing = EXPECTED_TABLES - found
        if missing:
            print(f"  FAIL  tables missing after apply: {sorted(missing)}")
            return 1

        print(f"  ok    tables: {', '.join(sorted(found))}")

        # Report the constraints that exist specifically because of
        # edgecaseMVP.md — if one silently failed to apply, the corresponding
        # defect is back and nothing else would surface it.
        guards = conn.execute(
            """
            SELECT conname FROM pg_constraint
            WHERE connamespace = %s::regnamespace
              AND conname IN ('leaf_path_uniq','leaf_cost_range',
                              'product_natural_key','product_provenance_known',
                              'product_price_provenance_known')
            ORDER BY 1
            """,
            (config.SCHEMA,),
        ).fetchall()
        print(f"  ok    edge-case guards: {', '.join(r[0] for r in guards)}")

    print("\nSchema applied. Next: python verify_phase0.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
