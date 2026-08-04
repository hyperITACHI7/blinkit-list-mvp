"""Phase 1 Tier C — synthetic products for leaves without real coverage.

Open Food Facts throttled hard during Phase 1, so real coverage reached only
a handful of leaves. That is architecture §5.6's documented fallback:
"Thin coverage -> invert: Tier C becomes primary, and the honesty badging
carries more weight." This is that inversion, executed deliberately.

TWO GUARDS, because edgecaseMVP.md C5 showed the architecture's stated one
(an INNER JOIN against leaf) is a no-op here — the prompt supplies the leaf,
so the join is satisfied by construction and rejects nothing.

  1. BRAND DENY-LIST. Any generated name containing a real brand token
     (harvested from the OFF import) is rejected outright. Synthetic products
     must never be attributed to a real company.
  2. GENERIC FORM. Names follow "<descriptor> <leaf> - <size>". A synthetic
     product should be recognisably generic on sight, reinforcing the
     non-photographic SVG tile decision in §5.5.

Prices are synthetic for EVERY product in this build, real or not (C3), and
are derived deterministically from the leaf's price band so re-runs are
reproducible.

    python gen_synthetic_products.py            # Groq variety + template fallback
    python gen_synthetic_products.py --offline  # template only, no LLM
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys

import config
from db import get_conn

BATCH = 12
PER_LEAF = 3

# Deterministic per-leaf price bands, in paise, keyed on consideration_cost.
# A grocery staple is cheap; an electronics accessory is not.
PRICE_BAND = {1: (1500, 9000), 2: (6000, 25000), 3: (15000, 60000),
              4: (40000, 150000), 5: (90000, 400000)}

DESCRIPTORS = ["Everyday", "Value", "Select", "Daily", "Fresh", "Classic",
               "Essential", "Homestyle"]

SIZES = {
    "Grocery & staples": ["500 g", "1 kg", "2 kg", "5 kg"],
    "Fruits & vegetables": ["250 g", "500 g", "1 kg"],
    "Dairy & breakfast": ["200 ml", "500 ml", "1 L", "200 g", "400 g"],
    "Snacks & munchies": ["50 g", "100 g", "150 g", "200 g"],
    "Beverages": ["250 ml", "600 ml", "1 L", "1.25 L"],
    "Ready to eat": ["70 g", "140 g", "300 g"],
    "Sauces & condiments": ["200 g", "500 g", "1 kg"],
    "Household essentials": ["1 unit", "2 pack", "5 pack", "500 ml",
                             "Set of 4", "Set of 6"],
    "Personal care": ["100 ml", "200 ml", "400 ml", "75 g"],
    "Beauty & cosmetics": ["30 ml", "50 ml", "100 ml"],
    "Pharmacy & wellness": ["10 tabs", "15 tabs", "1 unit", "100 ml"],
    "Baby care": ["200 g", "400 g", "1 pack"],
    "Pet care": ["400 g", "1 kg", "3 kg"],
    "Electronics accessories": ["1 unit"],
    "Pop culture & fandom": ["1 unit", "Small", "Medium", "Large", "One size"],
    "Stationery & office": ["1 unit", "Pack of 5", "Pack of 10"],
    "Fashion & accessories": ["1 unit", "Small", "Medium", "Large", "One size"],
    "Automotive": ["1 unit", "Set of 4", "500 ml"],
}
DEFAULT_SIZES = ["1 unit", "500 g", "1 kg"]


def price_for(leaf_id: int, cost: int, idx: int) -> int:
    """Deterministic price inside the leaf's band — seeded, so re-runs match."""
    lo, hi = PRICE_BAND.get(cost, PRICE_BAND[1])
    seed = int(hashlib.sha256(f"{leaf_id}:{idx}".encode()).hexdigest()[:8], 16)
    span = max(1, hi - lo)
    raw = lo + (seed % span)
    return int(round(raw / 100.0) * 100)          # whole rupees


def load_real_brands(conn) -> set[str]:
    """Brand tokens harvested from the real OFF import — the deny-list."""
    brands: set[str] = set()
    for (b,) in conn.execute(
            "SELECT DISTINCT brand FROM product "
            "WHERE provenance = 'REAL_OFF' AND brand IS NOT NULL").fetchall():
        for tok in re.split(r"[\s,&/-]+", (b or "").lower()):
            if len(tok) >= 3:
                brands.add(tok)
    # Well-known Indian FMCG names the OFF sample may not have covered.
    brands |= {"amul", "britannia", "haldiram", "haldirams", "parle", "nestle",
               "maggi", "tata", "itc", "dabur", "patanjali", "mother", "dairy",
               "bikaji", "balaji", "lays", "kurkure", "bingo", "cadbury",
               "coca", "cola", "pepsi", "sprite", "limca", "maaza", "thums",
               "colgate", "dettol", "lifebuoy", "surf", "vim", "harpic",
               "lizol", "himalaya", "nivea", "lakme", "pampers", "johnson",
               "pedigree", "whiskas", "bisleri", "kissan", "everest", "mdh"}
    # Franchise/character trademark terms (Phase 7 §Part C). These live in
    # `leaf.synonyms` for the "Pop culture & fandom" L1 so user text like
    # "spiderman figure" still resolves — this deny-list runs only against
    # GENERATED PRODUCT NAMES (violates_brand splits on the same regex), so
    # it blocks a synthetic listing from ever claiming to be an officially
    # licensed product without touching resolution at all.
    #
    # Single distinctive words only, same convention as "mother"/"dairy"
    # above for a two-word brand — a hyphenated or spaced multi-word entry
    # can never match a single token and would be dead weight. Deliberately
    # excludes generic words that collide with real grocery items elsewhere
    # in the catalogue ("star", "iron", "one", "captain") even though that
    # leaves some two-word franchise names only partially covered — this is
    # a backstop, not the primary defence: the primary defence is that the
    # leaf names it's asked to riff on are franchise-neutral to begin with.
    brands |= {"marvel", "spiderman", "spider", "batman", "avengers",
               "ironman", "thor", "hulk", "disney", "pixar", "naruto",
               "onepiece", "jujutsu", "pokemon", "potter", "funko",
               "lego", "ghibli"}
    # Tech, stationery and fashion real-brand tokens (catalog expansion,
    # 2026-07-29) — same reasoning as the franchise deny-list above: these
    # run only against GENERATED PRODUCT NAMES, never against
    # `leaf.synonyms`, so "wireless mouse" still resolves normally while a
    # synthetic listing can never claim to be a real Logitech/HP/etc product.
    brands |= {"apple", "samsung", "dell", "hp", "lenovo", "asus", "acer",
               "logitech", "boat", "jbl", "sony", "xiaomi", "oneplus",
               "realme", "mi"}
    brands |= {"classmate", "camlin", "doms", "natraj", "parker", "reynolds",
               "cello", "luxor", "faber", "castell", "apsara"}
    brands |= {"titan", "fastrack", "casio", "rayban", "woodland",
               "wildcraft"}
    return brands


def violates_brand(name: str, brands: set[str]) -> str | None:
    for tok in re.split(r"[\s,&/-]+", name.lower()):
        if tok in brands:
            return tok
    return None


def template_variants(leaf_name: str, l1: str, n: int) -> list[tuple[str, str]]:
    sizes = SIZES.get(l1, DEFAULT_SIZES)
    out = []
    for i in range(n):
        desc = DESCRIPTORS[i % len(DESCRIPTORS)]
        size = sizes[i % len(sizes)]
        out.append((f"{desc} {leaf_name}", size))
    return out


def groq_variants(client, leaves: list[dict]) -> dict[int, list[tuple[str, str]]]:
    """Ask for generic variants. Never asks for brands, and the result is
    brand-checked afterwards regardless of what the prompt said."""
    listing = "\n".join(
        f'{l["leaf_id"]}. {l["leaf_name"]} (category: {l["l1"]})' for l in leaves)
    sys_msg = (
        "You generate GENERIC supermarket product listings for a prototype. "
        "Never use a real brand name — these are unbranded generics. "
        "For any item in the 'Pop culture & fandom' category, describe it as "
        "a generic/unbranded collectible or apparel item (e.g. 'Superhero "
        "Print Graphic Tee') — never claim official licensing, never name a "
        "specific franchise, character, or studio. "
        "Return strict JSON only, no prose."
    )
    user = (
        f"For each item below, give {PER_LEAF} generic product variants.\n"
        f'Return JSON: {{"<id>": [{{"name": "...", "size": "..."}}, ...]}}\n'
        f"Names must be generic descriptors plus the product type, e.g. "
        f'"Everyday Whole Wheat Atta". Sizes must suit Indian retail packs.\n\n'
        f"{listing}"
    )
    content, _ = client.chat(
        [{"role": "system", "content": sys_msg},
         {"role": "user", "content": user}],
        max_tokens=1800, temperature=config.GROQ_TEMPERATURE)

    m = re.search(r"\{.*\}", content, re.S)
    if not m:
        return {}
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError:
        return {}

    out: dict[int, list[tuple[str, str]]] = {}
    for k, v in data.items():
        try:
            lid = int(k)
        except (TypeError, ValueError):
            continue
        rows = []
        for item in (v or [])[:PER_LEAF]:
            if isinstance(item, dict):
                nm = str(item.get("name", "")).strip()[:180]
                sz = str(item.get("size", "")).strip()[:40]
                if nm:
                    rows.append((nm, sz or "1 unit"))
        if rows:
            out[lid] = rows
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true",
                    help="template only, no Groq call")
    args = ap.parse_args()

    with get_conn() as conn:
        brands = load_real_brands(conn)
        targets = [
            {"leaf_id": r[0], "leaf_name": r[1], "l1": r[2], "cost": r[3]}
            for r in conn.execute(
                """
                SELECT l.leaf_id, l.leaf_name, l.l1, l.consideration_cost
                FROM leaf l
                LEFT JOIN product p ON p.leaf_id = l.leaf_id
                GROUP BY 1, 2, 3, 4
                HAVING count(p.product_id) < 3
                ORDER BY l.leaf_id
                """).fetchall()
        ]

        print("Phase 1 Tier C — synthetic products")
        print(f"  brand deny-list : {len(brands)} tokens")
        print(f"  leaves to fill  : {len(targets)}")

        generated: dict[int, list[tuple[str, str]]] = {}
        if not args.offline and targets:
            config.add_parent_to_path()
            try:
                from phase0.llm.groq_client import GroqClient, QuotaExhausted
                client = GroqClient()
                for i in range(0, len(targets), BATCH):
                    chunk = targets[i:i + BATCH]
                    try:
                        got = groq_variants(client, chunk)
                    except QuotaExhausted:
                        print("  !! Groq quota exhausted — templates for the rest")
                        break
                    except Exception as exc:
                        print(f"  !! Groq batch failed ({type(exc).__name__}) "
                              f"— templates for this batch")
                        continue
                    generated.update(got)
                    print(f"  .. batch {i // BATCH + 1}: "
                          f"{len(got)}/{len(chunk)} leaves from Groq")
            except SystemExit as exc:
                print(f"  !! Groq unavailable ({exc}) — templates only")

        inserted = rejected = templated = 0
        for t in targets:
            lid = t["leaf_id"]
            variants = generated.get(lid) or []

            clean: list[tuple[str, str]] = []
            for nm, sz in variants:
                bad = violates_brand(nm, brands)
                if bad:
                    rejected += 1
                    continue
                clean.append((nm, sz))

            if len(clean) < PER_LEAF:
                templated += 1
                have = {n.lower() for n, _ in clean}
                for nm, sz in template_variants(t["leaf_name"], t["l1"], PER_LEAF):
                    if len(clean) >= PER_LEAF:
                        break
                    if nm.lower() not in have:
                        clean.append((nm, sz))

            for idx, (nm, sz) in enumerate(clean[:PER_LEAF]):
                cur = conn.execute(
                    """
                    INSERT INTO product (leaf_id, name, brand, quantity,
                                         price_paise, image_ref, provenance,
                                         price_provenance, source_url)
                    VALUES (%s, %s, NULL, %s, %s, %s, 'SYNTHETIC_LLM',
                            'SYNTHETIC', NULL)
                    ON CONFLICT (leaf_id, name, quantity) DO NOTHING
                    """,
                    (lid, nm, sz, price_for(lid, t["cost"], idx),
                     f"svg:{lid}-{idx}"),
                )
                inserted += cur.rowcount

        # Backfill prices for the real OFF rows — OFF carries no retail price,
        # so these are synthetic too and already flagged as such (C3).
        priced = 0
        for pid, lid, cost in conn.execute(
                """
                SELECT p.product_id, p.leaf_id, l.consideration_cost
                FROM product p JOIN leaf l USING (leaf_id)
                WHERE p.price_paise IS NULL
                """).fetchall():
            conn.execute("UPDATE product SET price_paise = %s WHERE product_id = %s",
                         (price_for(lid, cost, pid % 7), pid))
            priced += 1

        # A leaf with no products cannot be rendered, so it must never be
        # named as a gap (edgecaseMVP.md 1.8).
        conn.execute(
            """
            UPDATE leaf l SET servable = EXISTS (
                SELECT 1 FROM product p WHERE p.leaf_id = l.leaf_id)
            """)

        stats = conn.execute(
            """
            SELECT count(*) FILTER (WHERE provenance = 'REAL_OFF'),
                   count(*) FILTER (WHERE provenance = 'SYNTHETIC_LLM'),
                   count(*),
                   count(DISTINCT leaf_id)
            FROM product
            """).fetchone()
        unservable = conn.execute(
            "SELECT count(*) FROM leaf WHERE NOT servable").fetchone()[0]

    print(f"\n  inserted        : {inserted}")
    print(f"  brand rejections: {rejected}  (deny-list working)")
    print(f"  leaves templated: {templated}")
    print(f"  prices assigned : {priced}")
    print(f"\n  REAL_OFF        : {stats[0]}")
    print(f"  SYNTHETIC_LLM   : {stats[1]}")
    print(f"  total products  : {stats[2]} across {stats[3]} leaves")
    print(f"  unservable leaves: {unservable}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
