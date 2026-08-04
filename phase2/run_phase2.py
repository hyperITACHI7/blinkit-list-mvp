"""Phase 2 — build the knowledge layer end to end.

    python run_phase2.py              # full run
    python run_phase2.py --no-s2      # skip the LLM source
    python run_phase2.py --gate-only  # re-run the gate over existing votes

Order matters: schema -> occasions -> S1..S4 -> gate -> ubiquity -> core recall.
The gate is separable on purpose — thresholds are meant to be re-tuned against
the gold set without re-fetching anything (§6.5).
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

import p2config
import sources
from gate import mark_ubiquitous, run_gate

import config as p1config          # noqa: E402
from db import get_conn            # noqa: E402
from resolve import normalise, resolve   # noqa: E402

SCHEMA_SQL = Path(__file__).resolve().parent / "schema_phase2.sql"


def setup(conn) -> None:
    conn.execute(SCHEMA_SQL.read_text(encoding="utf-8"))


def load_occasions(conn, embedder) -> list[dict]:
    path = p2config.DATA / "occasions.csv"
    with path.open(encoding="utf-8", newline="") as fh:
        rows = [r for r in csv.DictReader(fh) if r.get("phrase")]

    for r in rows:
        aliases = [normalise(a) for a in (r.get("aliases") or "").split("|") if a.strip()]
        vec = embedder.encode(
            f'{r["canonical_name"]}, {r["kind"]}', normalize_embeddings=True)
        lit = "[" + ",".join(f"{x:.6f}" for x in vec.tolist()) + "]"
        conn.execute(
            """
            INSERT INTO occasion (phrase, canonical_name, kind, aliases,
                                  sensitive, taxonomy_version, embedding)
            VALUES (%s, %s, %s, %s, %s, %s, %s::vector)
            ON CONFLICT (phrase) DO UPDATE SET
                canonical_name = EXCLUDED.canonical_name,
                kind           = EXCLUDED.kind,
                aliases        = EXCLUDED.aliases,
                sensitive      = EXCLUDED.sensitive,
                embedding      = EXCLUDED.embedding
            """,
            (normalise(r["phrase"]), r["canonical_name"].strip(), r["kind"].strip(),
             aliases, str(r.get("sensitive", "")).strip().lower() == "true",
             p1config.TAXONOMY_VERSION, lit))

    return [
        {"occasion_id": o[0], "phrase": o[1], "canonical_name": o[2],
         "kind": o[3], "aliases": o[4]}
        for o in conn.execute(
            "SELECT occasion_id, phrase, canonical_name, kind, aliases "
            "FROM occasion ORDER BY occasion_id").fetchall()
    ]


def load_core_items(conn, embedder) -> dict:
    """§6.7 — the completeness check. Verification, not authoring."""
    path = p2config.DATA / "core_items.csv"
    occ_ids = {r[0]: r[1] for r in conn.execute(
        "SELECT phrase, occasion_id FROM occasion").fetchall()}
    stats = {"rows": 0, "resolved": 0, "unmatched": []}

    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or line.startswith("occasion,"):
            continue
        occ, _, items = line.partition(",")
        oid = occ_ids.get(normalise(occ))
        if oid is None:
            continue
        for term in (t.strip() for t in items.split("|") if t.strip()):
            stats["rows"] += 1
            res = resolve(conn, term, embedder=embedder)
            if not res.resolved:
                stats["unmatched"].append(f"{occ}:{term}")
                continue
            conn.execute(
                "INSERT INTO occasion_core_item (occasion_id, leaf_id) "
                "VALUES (%s, %s) ON CONFLICT DO NOTHING", (oid, res.leaf_id))
            stats["resolved"] += 1
    return stats


def score_core_recall(conn) -> list[tuple[str, float, int, int]]:
    """Fraction of each occasion's obviously-required items the pipeline found.

    Below the bar the occasion is NOT servable — the input box says "I don't
    have a good list for that yet" rather than returning a partial one. A
    missing feature is survivable; a confidently wrong list is not.
    """
    rows = conn.execute(
        """
        SELECT o.occasion_id, o.canonical_name,
               count(c.leaf_id)                                   AS core_n,
               count(ol.leaf_id) FILTER (
                   WHERE ol.status IN ('auto_accept','human_confirmed')) AS found_n
        FROM occasion o
        LEFT JOIN occasion_core_item c ON c.occasion_id = o.occasion_id
        LEFT JOIN occasion_leaf ol
               ON ol.occasion_id = c.occasion_id AND ol.leaf_id = c.leaf_id
        GROUP BY o.occasion_id, o.canonical_name
        ORDER BY o.occasion_id
        """).fetchall()

    out = []
    for oid, name, core_n, found_n in rows:
        recall = (found_n / core_n) if core_n else 0.0
        servable = core_n > 0 and recall >= p2config.CORE_RECALL_BAR
        conn.execute("UPDATE occasion SET servable = %s WHERE occasion_id = %s",
                     (servable, oid))
        out.append((name, recall, found_n, core_n))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-s2", action="store_true", help="skip the LLM source")
    ap.add_argument("--gate-only", action="store_true",
                    help="re-run the gate over existing votes")
    args = ap.parse_args()

    from sentence_transformers import SentenceTransformer
    embedder = SentenceTransformer(p1config.EMBEDDING_MODEL)

    with get_conn() as conn:
        setup(conn)
        print("MVP Phase 2 — knowledge layer")

        leaves = conn.execute("SELECT count(*) FROM leaf").fetchone()[0]
        if leaves == 0:
            print("  FAIL  no leaves. Phase 2 cannot start before Phase 1 —\n"
                  "        the taxonomy join is what makes proposals safe.")
            return 1
        print(f"  leaves available : {leaves}\n")

        occ_rows = load_occasions(conn, embedder)
        print(f"  occasions        : {len(occ_rows)}")

        if not args.gate_only:
            occ_by_phrase = {r["phrase"]: r["occasion_id"] for r in occ_rows}

            s1 = sources.run_s1(conn, occ_by_phrase, embedder)
            print(f"  S1 recipe        : {s1['resolved']}/{s1['proposed']} resolved")
            if s1["unmatched"]:
                print(f"                     {len(s1['unmatched'])} terms did not "
                      f"resolve (filtered structurally)")

            s5 = sources.run_s5(conn, occ_by_phrase, embedder)
            print(f"  S5 authored      : {s5['resolved']}/{s5['proposed']} resolved "
                  f"across {s5['occasions']} occasions")
            if s5["unmatched"]:
                print(f"                     unmatched: {s5['unmatched'][:4]}")

            if args.no_s2:
                print("  S2 llm           : skipped")
            else:
                s2 = sources.run_s2(conn, occ_rows, embedder)
                print(f"  S2 llm           : {s2['resolved']}/{s2['proposed']} "
                      f"resolved across {s2['batches']} batches")

            s3 = sources.run_s3(conn, occ_rows, embedder)
            print(f"  S3 embedding     : {s3['resolved']}/{s3['proposed']} above floor")

            s4 = sources.run_s4(conn, occ_rows, embedder)
            print(f"  S4 corpus        : {s4['resolved']} votes from "
                  f"{s4['scanned']} real mentions")

        print()
        tally = run_gate(conn)
        total = tally["pairs"] or 1
        print(f"  GATE  {tally['votes']} votes -> {tally['pairs']} pairs")
        print(f"        auto_accept : {tally['auto_accept']:>4} "
              f"({tally['auto_accept']/total:.0%})")
        print(f"        review      : {tally['review']:>4} "
              f"({tally['review']/total:.0%})")
        print(f"        rejected    : {tally['rejected']:>4} "
              f"({tally['rejected']/total:.0%})")

        ubiq = mark_ubiquitous(conn)
        print(f"\n  ubiquitous leaves suppressed: {ubiq}")

        core = load_core_items(conn, embedder)
        print(f"  core items       : {core['resolved']}/{core['rows']} resolved")
        if core["unmatched"]:
            print(f"                     unmatched: {core['unmatched'][:4]}")

        recall = score_core_recall(conn)
        servable = conn.execute(
            "SELECT count(*) FROM occasion WHERE servable").fetchone()[0]

        conn.execute(
            """
            INSERT INTO gate_run (occasions, votes, pairs, auto_accepted,
                                  review_queued, rejected, notes)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (len(occ_rows), tally["votes"], tally["pairs"], tally["auto_accept"],
             tally["review"], tally["rejected"],
             f"servable={servable}/{len(occ_rows)}"))

        print(f"\n  Core-item recall (bar = {p2config.CORE_RECALL_BAR:.0%}):")
        for name, r, found, n in sorted(recall, key=lambda x: x[1]):
            flag = "ok  " if r >= p2config.CORE_RECALL_BAR else "BELOW"
            print(f"    {flag} {name:<22} {found}/{n}  {r:.0%}")

        print(f"\n  servable occasions: {servable}/{len(occ_rows)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
