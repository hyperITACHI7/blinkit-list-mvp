"""Phase 1 — embed every leaf.

Embeddings are tier 4 of the resolution cascade, not tier 1. Phase 0 measured
them at 0.22 on transliterated Hindi against a 0.17 noise floor, so they are
the last resort for English paraphrase the synonym table missed — not the
primary path (see resolve.py).

The vector is built from the leaf name PLUS its synonyms, so an English
paraphrase near any known alias still lands. Stamped with taxonomy_version:
a taxonomy change invalidates these (edgecaseMVP.md 6.4).

    python embed_leaves.py           # embed leaves missing a current vector
    python embed_leaves.py --force   # re-embed everything
"""

from __future__ import annotations

import argparse
import sys

import config
from db import get_conn


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    from sentence_transformers import SentenceTransformer
    model = SentenceTransformer(config.EMBEDDING_MODEL)

    with get_conn() as conn:
        if args.force:
            conn.execute("DELETE FROM leaf_embedding")

        rows = conn.execute(
            """
            SELECT l.leaf_id, l.leaf_name, l.l1, l.l2, l.synonyms
            FROM leaf l
            LEFT JOIN leaf_embedding e
                   ON e.leaf_id = l.leaf_id
                  AND e.taxonomy_version = l.taxonomy_version
            WHERE e.leaf_id IS NULL
            ORDER BY l.leaf_id
            """).fetchall()

        print("Phase 1 — leaf embeddings")
        print(f"  model   : {config.EMBEDDING_MODEL}")
        print(f"  to embed: {len(rows)}")
        if not rows:
            print("  nothing to do — all leaves current.")
            return 0

        texts = []
        for _, name, l1, l2, syn in rows:
            parts = [name, l2, l1] + list(syn or [])
            texts.append(", ".join(dict.fromkeys(p for p in parts if p)))

        vecs = model.encode(texts, normalize_embeddings=True,
                            batch_size=64, show_progress_bar=False)

        for (leaf_id, *_), vec in zip(rows, vecs):
            lit = "[" + ",".join(f"{x:.6f}" for x in vec.tolist()) + "]"
            conn.execute(
                """
                INSERT INTO leaf_embedding (leaf_id, vec, model, taxonomy_version)
                VALUES (%s, %s::vector, %s, %s)
                ON CONFLICT (leaf_id) DO UPDATE SET
                    vec = EXCLUDED.vec,
                    model = EXCLUDED.model,
                    taxonomy_version = EXCLUDED.taxonomy_version,
                    embedded_at = now()
                """,
                (leaf_id, lit, config.EMBEDDING_MODEL, config.TAXONOMY_VERSION))

        total = conn.execute("SELECT count(*) FROM leaf_embedding").fetchone()[0]
        leaves = conn.execute("SELECT count(*) FROM leaf").fetchone()[0]

    print(f"  embedded: {len(rows)}")
    print(f"  coverage: {total}/{leaves} leaves")
    return 0


if __name__ == "__main__":
    sys.exit(main())
