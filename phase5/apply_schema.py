"""Apply the Phase 5 schema."""

from __future__ import annotations

import sys

import p5config
from db import get_conn

def main() -> int:
    sql = (p5config.PHASE5_DIR / "schema_phase5.sql").read_text(encoding="utf-8")
    with get_conn() as conn:
        conn.execute(sql)
        n, = conn.execute(
            "SELECT count(*) FROM information_schema.tables "
            "WHERE table_schema='mvp' AND table_name IN "
            "('resolution_eval','metric_run')").fetchone()
    print(f"phase 5 schema applied — {n}/2 tables present")
    return 0 if n == 2 else 1


if __name__ == "__main__":
    sys.exit(main())
