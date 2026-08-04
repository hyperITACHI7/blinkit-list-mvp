"""Apply the Phase 6 schema."""

from __future__ import annotations

import sys

import p6config
from db import get_conn


def main() -> int:
    sql = (p6config.PHASE6_DIR / "schema_phase6.sql").read_text(encoding="utf-8")
    with get_conn() as conn:
        conn.execute(sql)
        rated, total = conn.execute(
            "SELECT count(*) FILTER (WHERE rating IS NOT NULL), count(*) "
            "FROM product").fetchone()
        tables, = conn.execute(
            "SELECT count(*) FROM information_schema.tables "
            "WHERE table_schema='mvp' AND table_name IN "
            "('chat_turn','cart_line','cart_omission')").fetchone()
    print(f"phase 6 schema applied — {tables}/3 tables, "
          f"{rated}/{total} products rated (all SYNTHETIC)")
    return 0 if tables == 3 and rated == total else 1


if __name__ == "__main__":
    sys.exit(main())
