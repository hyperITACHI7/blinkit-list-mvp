"""Phase 5.1 — export corpus candidates for hand-labelling.

Writes `data/candidates_raw.csv`. That file is INPUT to a human, not an answer.
It is deliberately not filtered against the taxonomy: doing so would select for
resolvable strings and make the resulting accuracy figure meaningless.

    python extract_candidates.py

The labeller then produces `data/resolution_gold.csv` with columns:

    input_text, input_class, gold_leaf_id, note

`gold_leaf_id` is the leaf the string SHOULD resolve to, or empty meaning
"no correct answer exists — the honest output is unresolved". Both are real
labels. A test set with no out-of-taxonomy strings cannot detect a resolver
that guesses.

`input_class` is required by edgecaseMVP.md 5.2 — accuracy must be reported
split by class, because one number over a mixed sample hides which class fails:

    clean        plain English catalogue-style name         "milk"
    hinglish     transliterated Hindi                       "doodh", "kaise kare"
    noisy        misspelling, truncation, run-on             "chesse", "grocerys"
    branded      brand name standing in for a category      "amul", "maggi"
    out_of_scope names a real product outside the taxonomy  "bluetooth", "strolley"
    not_product  no product named at all                    "on time", "parcel"
"""

from __future__ import annotations

import csv
import sys
from collections import Counter

import p5config
from probe_corpus import extract
from db import get_conn

EXPORT_N = 400


def main() -> int:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT text, source FROM public.raw_mentions "
            "WHERE text IS NOT NULL AND length(text) BETWEEN 30 AND 1200"
        ).fetchall()

    freq: Counter[str] = Counter()
    src: dict[str, str] = {}
    for text, source in rows:
        for c in extract(text):
            freq[c] += 1
            src.setdefault(c, source)

    p5config.DATA.mkdir(exist_ok=True)
    out = p5config.DATA / "candidates_raw.csv"
    with out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["candidate", "corpus_freq", "first_source"])
        for s, n in freq.most_common(EXPORT_N):
            w.writerow([s, n, src[s]])

    print(f"wrote {out}")
    print(f"  {len(freq):,} distinct candidates, top {EXPORT_N} exported")
    print(f"  extraction consulted: raw_mentions only — never `leaf`")
    return 0


if __name__ == "__main__":
    sys.exit(main())
