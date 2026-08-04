"""Phase 1 — load the Level-3 taxonomy.

Reads data/taxonomy_seed.csv into mvp.leaf. Idempotent: keyed on the
(l1, l2, leaf_name) path, so re-running updates rather than duplicating
(edgecaseMVP.md 1.5).

Synonyms are loaded as first-class data, not decoration. Phase 0's Hinglish
probe measured embedding similarity for transliterated Hindi at 0.22 against
a 0.17 noise floor — unusable. The synonym column is therefore the PRIMARY
resolution mechanism for Indian-language terms, not a fallback (see
README.md "Findings" and edgecaseMVP.md C4).

    python load_taxonomy.py
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import config
from db import get_conn

SEED = Path(__file__).resolve().parent / "data" / "taxonomy_seed.csv"


def norm(s: str) -> str:
    return " ".join(s.strip().lower().split())


def parse_bool(v: str) -> bool:
    return str(v).strip().lower() in {"1", "true", "yes", "y"}


def main() -> int:
    if not SEED.exists():
        print(f"  FAIL  seed not found: {SEED}")
        return 1

    with SEED.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        print("  FAIL  seed is empty")
        return 1

    seen: set[tuple[str, str, str]] = set()
    dupes: list[str] = []
    payload = []
    for r in rows:
        key = (norm(r["l1"]), norm(r["l2"]), norm(r["leaf_name"]))
        if key in seen:
            dupes.append(" / ".join(key))
            continue
        seen.add(key)

        syn = [norm(s) for s in (r.get("synonyms") or "").split("|") if s.strip()]
        # The leaf's own name is always resolvable without needing to be
        # repeated in the synonyms column.
        syn = sorted({s for s in syn if s != norm(r["leaf_name"])})

        payload.append((
            r["l1"].strip(), r["l2"].strip(), r["leaf_name"].strip(), syn,
            int(r.get("consideration_cost") or 1),
            parse_bool(r.get("sensitive", "")),
            parse_bool(r.get("ubiquitous", "")),
            config.TAXONOMY_VERSION,
        ))

    if dupes:
        print(f"  warn  {len(dupes)} duplicate path(s) skipped: {dupes[:3]}")

    with get_conn() as conn:
        before = conn.execute("SELECT count(*) FROM leaf").fetchone()[0]
        for p in payload:
            conn.execute(
                """
                INSERT INTO leaf (l1, l2, leaf_name, synonyms, consideration_cost,
                                  sensitive, ubiquitous, taxonomy_version,
                                  source, source_url)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'manual', NULL)
                ON CONFLICT (l1, l2, leaf_name) DO UPDATE SET
                    synonyms           = EXCLUDED.synonyms,
                    consideration_cost = EXCLUDED.consideration_cost,
                    sensitive          = EXCLUDED.sensitive,
                    ubiquitous         = EXCLUDED.ubiquitous,
                    taxonomy_version   = EXCLUDED.taxonomy_version
                """,
                p,
            )
        after = conn.execute("SELECT count(*) FROM leaf").fetchone()[0]

        stats = conn.execute(
            """
            SELECT count(*)                                          AS leaves,
                   count(DISTINCT l1)                                AS l1s,
                   count(DISTINCT (l1, l2))                          AS l2s,
                   count(*) FILTER (WHERE sensitive)                 AS sensitive,
                   count(*) FILTER (WHERE ubiquitous)                AS ubiquitous,
                   sum(cardinality(synonyms))                        AS syn_total,
                   count(*) FILTER (WHERE cardinality(synonyms) = 0) AS no_syn
            FROM leaf
            """
        ).fetchone()

    leaves, l1s, l2s, sens, ubiq, syn_total, no_syn = stats
    print("Phase 1 — taxonomy loaded")
    print(f"  leaves          : {leaves}  (+{after - before} new, "
          f"{len(payload) - (after - before)} updated)")
    print(f"  L1 / L2 nodes   : {l1s} / {l2s}")
    print(f"  synonyms        : {syn_total} total, "
          f"{syn_total / leaves:.1f} per leaf, {no_syn} leaves with none")
    print(f"  sensitive       : {sens}   (deny-list, never suggested)")
    print(f"  ubiquitous      : {ubiq}   (staples, excluded from suggestions)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
