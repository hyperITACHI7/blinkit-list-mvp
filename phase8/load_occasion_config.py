"""Phase 8 — load the clarify-question config and per-item quantity coverage.

Mirrors build/load_taxonomy.py's upsert style: idempotent, keyed on the
natural identity (occasion phrase; (occasion, leaf) pair), safe to re-run.

    python load_occasion_config.py
"""

from __future__ import annotations

import csv
import sys

import p8config
from db import get_conn
from resolve import normalise


def parse_bool(v: str) -> bool:
    return str(v).strip().lower() in {"1", "true", "yes", "y"}


def _read_csv_rows(path) -> list[dict]:
    """csv.DictReader treats its first line as the header unconditionally —
    a leading '#' comment block (the convention every data file in this
    project uses) would otherwise become the header row itself. Strip
    comment/blank lines first, same as sources.py's raw-line skip."""
    lines = [ln for ln in path.read_text(encoding="utf-8").splitlines()
             if ln.strip() and not ln.lstrip().startswith("#")]
    return list(csv.DictReader(lines))


def load_clarify_config(conn) -> int:
    path = p8config.DATA / "occasion_clarify_config.csv"
    rows = [r for r in _read_csv_rows(path) if r.get("occasion")]

    updated = 0
    for r in rows:
        phrase = normalise(r["occasion"])
        label = (r.get("quantity_unit_label") or "").strip() or None
        cur = conn.execute(
            "UPDATE occasion SET ask_budget=%s, ask_quantity=%s, "
            "quantity_unit_label=%s WHERE phrase=%s",
            (parse_bool(r["ask_budget"]), parse_bool(r["ask_quantity"]),
             label, phrase))
        if cur.rowcount == 0:
            print(f"  !! no occasion row for phrase {phrase!r} — skipped")
            continue
        updated += 1
    return updated


def load_quantity_coverage(conn) -> tuple[int, list[str]]:
    path = p8config.DATA / "occasion_leaf_qty.csv"
    rows = [r for r in _read_csv_rows(path) if r.get("occasion")]

    occ_ids = {r[0]: r[1] for r in conn.execute(
        "SELECT phrase, occasion_id FROM occasion").fetchall()}

    inserted, unmatched = 0, []
    for r in rows:
        phrase = normalise(r["occasion"])
        occ_id = occ_ids.get(phrase)
        if occ_id is None:
            unmatched.append(f"{r['occasion']} (occasion not found)")
            continue
        leaf_row = conn.execute(
            "SELECT leaf_id FROM leaf WHERE leaf_name = %s", (r["leaf"],)).fetchone()
        if leaf_row is None:
            unmatched.append(f"{r['occasion']}:{r['leaf']} (leaf not found)")
            continue
        conn.execute(
            "INSERT INTO occasion_leaf_qty (occasion_id, leaf_id, coverage) "
            "VALUES (%s,%s,%s) ON CONFLICT (occasion_id, leaf_id) "
            "DO UPDATE SET coverage = EXCLUDED.coverage",
            (occ_id, leaf_row[0], float(r["coverage"])))
        inserted += 1
    return inserted, unmatched


def main() -> int:
    with get_conn() as conn:
        n_config = load_clarify_config(conn)
        n_qty, unmatched = load_quantity_coverage(conn)

        print("Phase 8 — occasion clarify config + quantity coverage")
        print(f"  clarify config rows applied : {n_config}")
        print(f"  quantity coverage rows      : {n_qty}")
        if unmatched:
            print(f"  !! {len(unmatched)} unmatched: {unmatched[:5]}")

        counts = conn.execute(
            "SELECT count(*) FILTER (WHERE ask_budget), "
            "count(*) FILTER (WHERE ask_quantity) FROM occasion").fetchone()
        print(f"  occasions with ask_budget=true   : {counts[0]}")
        print(f"  occasions with ask_quantity=true : {counts[1]}")
    return 1 if unmatched else 0


if __name__ == "__main__":
    sys.exit(main())
