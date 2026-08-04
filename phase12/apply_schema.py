"""Apply schema_phase12.sql on its own.

phase4/app.py's preflight() already applies it on every boot, so this exists
only for the build sequence — enrich_leaves.py needs the table before the app
has ever run.
"""

from __future__ import annotations

from pathlib import Path

import p12config  # noqa: F401  — sys.path wiring
from db import get_conn

if __name__ == "__main__":
    sql = (Path(__file__).resolve().parent / "schema_phase12.sql").read_text(
        encoding="utf-8")
    with get_conn() as conn:
        conn.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
        conn.execute(sql)
        n, = conn.execute("SELECT count(*) FROM leaf_enrichment").fetchone()
    print(f"  OK    schema_phase12 applied — leaf_enrichment has {n} rows")
