"""Phase 0 — verify the exit criteria.

phased_architectureMVP.md §4 defines three:

  1. schema applied
  2. embedding model loads and encodes a test string
  3. a Groq call succeeds at temperature=0

This script checks all three, plus two integration checks the criteria imply
but do not state: that a real 384-d vector round-trips through the VECTOR
column, and that temperature=0 is actually deterministic (the parent project
lost weeks to an unpinned temperature flipping labels between identical
calls). Results are written to mvp.phase_check.

    python verify_phase0.py            # all checks
    python verify_phase0.py --no-groq  # skip the network call

Exit code 0 only if every required check passes.
"""

from __future__ import annotations

import argparse
import sys
import time

import config
from db import get_conn, record_check, schema_exists, table_names

PHASE = "phase0"
REQUIRED_TABLES = {"leaf", "product", "leaf_embedding", "phase_check"}


class Results:
    def __init__(self) -> None:
        self.rows: list[tuple[str, bool, str]] = []

    def add(self, name: str, passed: bool, detail: str) -> bool:
        self.rows.append((name, passed, detail))
        print(f"  {'ok  ' if passed else 'FAIL'}  {name}: {detail}")
        return passed


# ---------------------------------------------------------------------------
# 1. schema
# ---------------------------------------------------------------------------
def check_schema(conn, r: Results) -> bool:
    if not schema_exists(conn):
        return r.add("schema", False, f"schema {config.SCHEMA!r} does not exist "
                                      f"— run setup_db.py first")

    found = set(table_names(conn))
    missing = REQUIRED_TABLES - found
    if missing:
        return r.add("schema", False, f"missing tables {sorted(missing)}")

    ok = r.add("schema", True, f"{len(found)} tables in {config.SCHEMA!r}")

    # The constraints that exist because of edgecaseMVP.md. If one is absent
    # the defect it guards against is silently back.
    want = {"leaf_path_uniq", "leaf_cost_range", "product_natural_key",
            "product_provenance_known", "product_price_provenance_known"}
    have = {
        row[0] for row in conn.execute(
            "SELECT conname FROM pg_constraint WHERE connamespace = %s::regnamespace",
            (config.SCHEMA,),
        ).fetchall()
    }
    absent = want - have
    ok &= r.add("edge-case guards", not absent,
                "all present" if not absent else f"missing {sorted(absent)}")

    # leaf_name alone must NOT be unique — identity is the (l1,l2,leaf_name)
    # path, or "Dark chocolate" under two parents collides (edgecase 1.1).
    bad = conn.execute(
        """
        SELECT count(*) FROM pg_constraint
        WHERE connamespace = %s::regnamespace AND contype = 'u'
          AND conrelid = 'leaf'::regclass
          AND array_length(conkey, 1) = 1
        """,
        (config.SCHEMA,),
    ).fetchone()[0]
    ok &= r.add("leaf identity is a path", bad == 0,
                "no single-column UNIQUE on leaf" if bad == 0
                else f"{bad} single-column UNIQUE constraint(s) present")
    return ok


# ---------------------------------------------------------------------------
# 2. embeddings
# ---------------------------------------------------------------------------
def check_embeddings(conn, r: Results) -> bool:
    t0 = time.time()
    try:
        from sentence_transformers import SentenceTransformer
    except Exception as exc:
        return r.add("embedding import", False, f"{type(exc).__name__}: {exc}")

    try:
        model = SentenceTransformer(config.EMBEDDING_MODEL)
    except Exception as exc:
        return r.add("embedding model load", False, f"{type(exc).__name__}: {exc}")

    load_s = time.time() - t0
    vec = model.encode("aloo bhujia", normalize_embeddings=True)
    dim = int(vec.shape[0])

    ok = r.add("embedding model", dim == config.EMBEDDING_DIM,
               f"{config.EMBEDDING_MODEL} loaded in {load_s:.1f}s, dim={dim}")
    if dim != config.EMBEDDING_DIM:
        return False

    # Round-trip a real vector through the VECTOR(384) column. The exit
    # criteria say "encodes a test string" but the integration risk is the
    # column, not the encoder — a dim mismatch only shows up on write.
    try:
        conn.execute("DROP TABLE IF EXISTS _phase0_vec_probe")
        conn.execute("CREATE TEMP TABLE _phase0_vec_probe (v VECTOR(384))")
        conn.execute("INSERT INTO _phase0_vec_probe (v) VALUES (%s)",
                     ("[" + ",".join(f"{x:.6f}" for x in vec.tolist()) + "]",))
        back = conn.execute(
            "SELECT v <=> v FROM _phase0_vec_probe").fetchone()[0]
        conn.execute("DROP TABLE _phase0_vec_probe")
        ok &= r.add("vector round-trip", abs(float(back)) < 1e-6,
                    f"384-d vector stored and compared (self-distance {float(back):.1e})")
    except Exception as exc:
        ok &= r.add("vector round-trip", False, f"{type(exc).__name__}: {exc}")

    # OBSERVATION ONLY — not a Phase 0 gate. edgecaseMVP.md C4 flags Hinglish
    # resolution as the riskiest unknown in the whole build, and the formal
    # go/no-go is Phase 1.0. Printing it now costs nothing and gives an early
    # read on whether an English-trained model can see these as related.
    import numpy as np
    pairs = [("kothmir", "coriander"), ("atta", "wheat flour"),
             ("kothmir", "battery")]
    embs = {w: model.encode(w, normalize_embeddings=True)
            for w in {w for p in pairs for w in p}}
    sims = ", ".join(f"{a}/{b}={float(np.dot(embs[a], embs[b])):.2f}"
                     for a, b in pairs)
    print(f"        (observation, not a gate) cosine similarity: {sims}")
    print("        Hinglish resolution is formally gated in Phase 1.0 "
          "(edgecaseMVP.md C4).")
    return ok


# ---------------------------------------------------------------------------
# 3. Groq at temperature=0
# ---------------------------------------------------------------------------
def check_groq(conn, r: Results) -> bool:
    config.add_parent_to_path()
    try:
        from phase0.llm.groq_client import GroqClient, QuotaExhausted
    except Exception as exc:
        return r.add("groq import", False,
                     f"cannot import parent client: {type(exc).__name__}: {exc}")

    msgs = [{"role": "user",
             "content": "Reply with exactly one word: the colour of a ripe banana."}]
    try:
        client = GroqClient()
        first, usage = client.chat(msgs, max_tokens=16,
                                   temperature=config.GROQ_TEMPERATURE)
    except QuotaExhausted as exc:
        return r.add("groq call", False, f"quota exhausted: {exc}")
    except SystemExit as exc:
        return r.add("groq call", False, str(exc))
    except Exception as exc:
        return r.add("groq call", False, f"{type(exc).__name__}: {exc}")

    rl = client.rate_limits
    ok = r.add("groq call", True,
               f"temp={config.GROQ_TEMPERATURE}, "
               f"{usage.get('total_tokens', '?')} tokens, "
               f"reply={first.strip()[:40]!r}")

    # Rate-limit headers are the throttling source of truth (parent §3.5).
    ok &= r.add("rate-limit headers", rl.remaining_tokens is not None,
                f"remaining_tokens={rl.remaining_tokens}, "
                f"remaining_requests={rl.remaining_requests}, "
                f"reset={rl.reset_tokens}")

    # Determinism. The reason temperature is pinned at all.
    try:
        second, _ = client.chat(msgs, max_tokens=16,
                                temperature=config.GROQ_TEMPERATURE)
        same = first.strip() == second.strip()
        ok &= r.add("temperature=0 determinism", same,
                    "identical replies on repeat call" if same
                    else f"DIVERGED: {first.strip()!r} vs {second.strip()!r}")
    except Exception as exc:
        ok &= r.add("temperature=0 determinism", False, f"{type(exc).__name__}: {exc}")
    return ok


# ---------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-groq", action="store_true",
                    help="skip the network call (offline verification)")
    args = ap.parse_args()

    print("MVP Phase 0 — exit criteria")
    print(config.summary())
    print()

    r = Results()
    with get_conn() as conn:
        ok = check_schema(conn, r)
        if not ok:
            print("\nSchema check failed — run setup_db.py first.")
            return 1

        ok &= check_embeddings(conn, r)

        if args.no_groq:
            print("  skip  groq: --no-groq")
        else:
            ok &= check_groq(conn, r)

        for name, passed, detail in r.rows:
            record_check(conn, PHASE, name, passed, detail)

    total = len(r.rows)
    passed = sum(1 for _, p, _ in r.rows if p)
    print(f"\n{passed}/{total} checks passed."
          f"{'' if ok else '  ** PHASE 0 NOT COMPLETE **'}")
    if ok:
        print("Phase 0 exit criteria met. Next: Phase 1.0 — OFF coverage check "
              "and the Hinglish resolution gate.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
