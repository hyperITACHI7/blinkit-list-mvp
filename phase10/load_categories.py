"""Phase 10 — load category aliases from CSV into `category_alias`.

Refuses to load an alias naming a category the taxonomy does not have, so a
typo fails loudly here instead of silently never matching at runtime. Also
reports (but does not reject) aliases that are ALSO a leaf name or leaf
synonym: those still work on an explicit browse, but any other route hits the
leaf resolver first and never reaches them, so the row is worth a second look
rather than an error. Reporting them is what stops the alias file rotting.

    python load_categories.py
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import p10config  # noqa: F401  (sys.path wiring: build, phase6, phase7)
from db import get_conn

CSV_PATH = Path(__file__).resolve().parent / "data" / "category_aliases.csv"


def read_rows(path: Path) -> list[dict]:
    """Strips '#' comment lines BEFORE DictReader sees them. A commented
    preamble above the header made DictReader treat the first comment as
    the header row once already (Phase 8) — the file stays commented
    because the comments are the documentation, so the reader adapts."""
    lines = [ln for ln in path.read_text(encoding="utf-8").splitlines()
             if not ln.lstrip().startswith("#")]
    return list(csv.DictReader(lines))


def main() -> int:
    rows = read_rows(CSV_PATH)
    with get_conn() as conn:
        conn.execute(open(Path(__file__).resolve().parent /
                          "schema_phase10.sql", encoding="utf-8").read())

        known_l1 = {r[0] for r in conn.execute(
            "SELECT DISTINCT l1 FROM leaf").fetchall()}
        known_l2 = {r[0] for r in conn.execute(
            "SELECT DISTINCT l2 FROM leaf").fetchall()}

        bad = [r for r in rows
               if (r["level"] == "l1" and r["cat_name"] not in known_l1)
               or (r["level"] == "l2" and r["cat_name"] not in known_l2)]
        if bad:
            print("REFUSING TO LOAD — these name a category the taxonomy "
                  "does not have:", file=sys.stderr)
            for r in bad:
                print(f"  {r['alias']!r} -> {r['level']} {r['cat_name']!r}",
                      file=sys.stderr)
            return 1

        conn.execute("DELETE FROM category_alias")
        for r in rows:
            conn.execute(
                "INSERT INTO category_alias (alias, level, cat_name) "
                "VALUES (%s,%s,%s) ON CONFLICT (alias) DO UPDATE SET "
                "level = EXCLUDED.level, cat_name = EXCLUDED.cat_name",
                (r["alias"].strip().lower(), r["level"], r["cat_name"]))

        shadowed = [r[0] for r in conn.execute(
            """
            SELECT ca.alias FROM category_alias ca
            WHERE EXISTS (SELECT 1 FROM leaf l
                          WHERE lower(l.leaf_name) = ca.alias
                             OR ca.alias = ANY(SELECT lower(s)
                                               FROM unnest(l.synonyms) s))
            ORDER BY ca.alias
            """).fetchall()]

    print(f"Loaded {len(rows)} category aliases.")
    if shadowed:
        print(f"NOTE: {len(shadowed)} alias(es) are also a leaf name or leaf "
              f"synonym — they fire on an explicit browse, but every other "
              f"route resolves them to that leaf first: {', '.join(shadowed)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
