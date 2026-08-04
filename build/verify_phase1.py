"""Phase 1 — verify the catalogue and measure the resolution cascade.

Checks the catalogue is complete and honestly labelled, then runs the real
measurement this build exists to produce: leaf-resolution accuracy, REPORTED
SPLIT BY INPUT CLASS. A single aggregate would hide the Hinglish failure
entirely, which is exactly what edgecaseMVP.md 5.2 warns against.

    python verify_phase1.py
"""

from __future__ import annotations

import sys

import config
from db import get_conn, record_check
from resolve import resolve, GENERIC_TERMS, ENABLE_EMBEDDING_TIER

PHASE = "phase1"

# Held-out probe set. Each case names the leaf it SHOULD resolve to, so this
# measures correctness, not just "did something come back".
CASES: list[tuple[str, str, str]] = [
    # -- clean English (what the architecture assumed) --------------------
    ("english", "paper napkins",        "Paper napkins"),
    ("english", "toothpaste",           "Toothpaste"),
    ("english", "basmati rice",         "Basmati rice"),
    ("english", "fresh cream",          "Fresh cream"),
    ("english", "dark chocolate",       "Dark chocolate"),
    ("english", "garbage bags",         "Garbage bags"),
    ("english", "green tea",            "Green tea"),
    ("english", "sunscreen",            "Sunscreen"),
    ("english", "eggs",                 "Eggs"),
    ("english", "instant coffee",       "Instant coffee"),

    # -- transliterated Hindi (the case embeddings could not do) ----------
    ("translit", "kothmir",             "Coriander leaves"),
    ("translit", "dhaniya",             "Coriander leaves"),
    ("translit", "atta",                "Whole wheat atta"),
    ("translit", "haldi",               "Haldi powder"),
    ("translit", "jeera",               "Jeera"),
    ("translit", "doodh",               "Toned milk"),
    ("translit", "namak",               "Salt"),
    ("translit", "chawal",              "Basmati rice"),
    ("translit", "dahi",                "Curd"),
    ("translit", "pyaz",                "Onion"),
    ("translit", "makhan",              "Butter"),
    ("translit", "besan",               "Besan"),
    ("translit", "gud",                 "Jaggery"),
    ("translit", "maida",               "Maida"),
    ("translit", "hing",                "Hing"),

    # -- code-mixed / typo'd (how people actually type) -------------------
    ("codemix", "maggi noodel",         "Instant noodles"),
    ("codemix", "dish soap",            "Dishwash liquid"),
    ("codemix", "chai patti",           "Tea leaves"),
    ("codemix", "aloo bhujia",          "Aloo bhujia"),
    ("codemix", "kitchen towel",        "Kitchen towel"),
    ("codemix", "shimla mirch",         "Capsicum"),
    ("codemix", "adrak lehsun paste",   "Ginger garlic paste"),
    ("codemix", "hari mirch",           "Green chilli"),

    # -- must NOT resolve (honest failure beats a wrong guess) ------------
    ("reject", "deep sea sonar",        None),
    ("reject", "mortgage refinancing",  None),
    ("reject", "quantum entanglement",  None),
]


class R:
    def __init__(self):
        self.rows = []

    def add(self, name, passed, detail):
        self.rows.append((name, passed, detail))
        print(f"  {'ok  ' if passed else 'FAIL'}  {name}: {detail}")
        return passed


def check_catalogue(conn, r: R) -> bool:
    leaves, servable, sens, ubiq = conn.execute(
        """
        SELECT count(*), count(*) FILTER (WHERE servable),
               count(*) FILTER (WHERE sensitive),
               count(*) FILTER (WHERE ubiquitous)
        FROM leaf
        """).fetchone()
    ok = r.add("taxonomy", leaves >= 100,
               f"{leaves} leaves, {servable} servable, {sens} sensitive, "
               f"{ubiq} ubiquitous")

    real, syn, total, covered = conn.execute(
        """
        SELECT count(*) FILTER (WHERE provenance='REAL_OFF'),
               count(*) FILTER (WHERE provenance='SYNTHETIC_LLM'),
               count(*), count(DISTINCT leaf_id)
        FROM product
        """).fetchone()
    ok &= r.add("products", covered == leaves,
                f"{total} products ({real} REAL_OFF / {syn} SYNTHETIC_LLM) "
                f"across {covered}/{leaves} leaves")

    # Every product must carry a price, and every price in this build is
    # synthetic — OFF is not a retail catalogue (edgecaseMVP.md C3).
    nopr, realpr = conn.execute(
        """
        SELECT count(*) FILTER (WHERE price_paise IS NULL),
               count(*) FILTER (WHERE price_provenance='REAL')
        FROM product
        """).fetchone()
    ok &= r.add("prices", nopr == 0 and realpr == 0,
                f"{nopr} unpriced, {realpr} claiming REAL price "
                f"(both must be 0 — all prices are synthetic)")

    emb, = conn.execute("SELECT count(*) FROM leaf_embedding").fetchone()
    ok &= r.add("embeddings", emb == leaves, f"{emb}/{leaves} leaves embedded")

    orphan, = conn.execute(
        "SELECT count(*) FROM leaf WHERE servable AND NOT EXISTS "
        "(SELECT 1 FROM product p WHERE p.leaf_id = leaf.leaf_id)").fetchone()
    ok &= r.add("servable flag", orphan == 0,
                f"{orphan} leaves marked servable with no products")
    return ok


def check_resolution(conn, r: R) -> bool:
    from sentence_transformers import SentenceTransformer
    model = SentenceTransformer(config.EMBEDDING_MODEL)

    buckets: dict[str, list[bool]] = {}
    kinds: dict[str, int] = {}
    failures: list[str] = []

    for cls, query, expect in CASES:
        res = resolve(conn, query, embedder=model)
        if expect is None:
            good = not res.resolved
        else:
            good = res.resolved and res.leaf_name == expect
        buckets.setdefault(cls, []).append(good)
        kinds[res.match_kind] = kinds.get(res.match_kind, 0) + 1
        if not good:
            failures.append(f"{query!r} -> {res.leaf_name or 'UNRESOLVED'} "
                            f"(wanted {expect or 'UNRESOLVED'})")

    print("\n  Resolution accuracy by input class "
          "(edgecaseMVP.md 5.2 — never report this as one number):")
    ok = True
    for cls in ("english", "translit", "codemix", "reject"):
        b = buckets.get(cls, [])
        if not b:
            continue
        acc = sum(b) / len(b)
        print(f"    {cls:<9} {sum(b):>2}/{len(b):<3} {acc:6.0%}")
        ok &= acc >= 0.80

    print(f"\n  Match paths used: "
          f"{', '.join(f'{k}={v}' for k, v in sorted(kinds.items()))}")
    if failures:
        print("  Misses:")
        for f in failures[:8]:
            print(f"    - {f}")

    overall = sum(sum(b) for b in buckets.values()) / len(CASES)
    r.add("resolution", ok, f"{overall:.0%} overall, all classes >=80%"
          if ok else f"{overall:.0%} overall, a class fell below 80%")

    # The headline claim: the cascade fixed what embeddings could not.
    tb = buckets.get("translit", [])
    r.add("Hinglish recovered", sum(tb) / len(tb) >= 0.9 if tb else False,
          f"{sum(tb)}/{len(tb)} transliterated terms resolve "
          f"(embedding-only scored 0.22 vs 0.17 noise in Phase 0)")

    # --- the generic guard must not shadow a real category ------------------
    # The guard returns UNRESOLVED before any lookup runs, so a term that is
    # secretly a real leaf name or synonym would become permanently
    # unreachable, silently. That is the one way this fix could do harm, so it
    # is asserted rather than assumed.
    shadowed = conn.execute(
        """
        SELECT leaf_name FROM leaf WHERE lower(leaf_name) = ANY(%(g)s)
        UNION ALL
        SELECT l.leaf_name FROM leaf l, unnest(l.synonyms) s
        WHERE lower(s) = ANY(%(g)s)
        """, {"g": sorted(GENERIC_TERMS)}).fetchall()
    r.add("generic guard shadows nothing", not shadowed,
          f"{len(GENERIC_TERMS)} category-level terms resolve to nothing, and "
          f"none is a real leaf name or synonym"
          if not shadowed else f"SHADOWED: {[x[0] for x in shadowed]}")

    # The guard's whole purpose, stated as a test.
    leaked = [t for t in ("food", "snacks", "vegetables", "fruits", "grocery")
              if resolve(conn, t, embedder=model).resolved]
    r.add("category words resolve to nothing", not leaked,
          "'food', 'snacks', 'vegetables', 'fruits', 'grocery' all return "
          "UNRESOLVED — before the fix these gave Cat food, Dark chocolate, "
          "Spinach, Banana and Sugar"
          if not leaked else f"still resolving: {leaked}")

    # The embedding tier is off, and that is a decision with evidence.
    r.add("embedding tier disabled", not ENABLE_EMBEDDING_TIER,
          "22% precision on Phase 5's corpus sample, and its correct matches "
          "score LOWER than its wrong ones, so no threshold separates them")
    return ok


def main() -> int:
    print("MVP Phase 1 — catalogue + resolution")
    print(config.summary())
    print()
    r = R()
    with get_conn() as conn:
        ok = check_catalogue(conn, r)
        ok &= check_resolution(conn, r)
        for name, passed, detail in r.rows:
            record_check(conn, PHASE, name, passed, detail)

    passed = sum(1 for _, p, _ in r.rows if p)
    print(f"\n{passed}/{len(r.rows)} checks passed."
          f"{'' if ok else '  ** PHASE 1 NOT COMPLETE **'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
