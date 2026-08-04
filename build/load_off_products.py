"""Phase 1 Tier A — real Indian products from Open Food Facts.

OFF is ODbL-licensed and offers a public read API. This loader is deliberately
polite: long pacing, on-disk caching, and resumable. The first version of the
coverage probe fired ~5 req/s, lost 21 of 26 categories to throttling, and
then got the client throttled for the rest of the session. Do not repeat that.

  - every category response is cached under data/off_cache/
  - a cached category is never re-fetched
  - throttling stops the run cleanly rather than backing off for hours
  - re-running picks up where it stopped

    python load_off_products.py            # fetch missing, load all cached
    python load_off_products.py --cached   # load from cache only, no network

Products land with provenance REAL_OFF. Prices do NOT come from OFF (it is a
food-facts database, not a retail catalogue) — they are generated separately
and flagged price_provenance='SYNTHETIC' (edgecaseMVP.md C3).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import httpx

from db import get_conn

CACHE = Path(__file__).resolve().parent / "data" / "off_cache"
BASE = "https://world.openfoodfacts.org/api/v2/search"
UA = "DiscoveryEngineMVP/0.1 (academic case study; non-commercial)"
PACE_S = 10.0
PER_CATEGORY = 40

# OFF category tag -> (l1, l2, leaf_name) in our taxonomy.
# OFF uses its own crowd-maintained taxonomy, so this is an explicit mapping,
# not an assumed match (edgecaseMVP.md 1.4 — this is a vocabulary-alignment
# problem, not a string join).
MAPPING: list[tuple[str, tuple[str, str, str]]] = [
    ("en:milks",              ("Dairy & breakfast", "Milk", "Toned milk")),
    ("en:yogurts",            ("Dairy & breakfast", "Curd & paneer", "Curd")),
    ("en:cheeses",            ("Dairy & breakfast", "Butter & cheese", "Cheese slices")),
    ("en:butters",            ("Dairy & breakfast", "Butter & cheese", "Butter")),
    ("en:breakfast-cereals",  ("Dairy & breakfast", "Cereal & spreads", "Cornflakes")),
    ("en:jams",               ("Dairy & breakfast", "Cereal & spreads", "Jam")),
    ("en:honeys",             ("Dairy & breakfast", "Cereal & spreads", "Honey")),
    ("en:salty-snacks",       ("Snacks & munchies", "Namkeen", "Mixture namkeen")),
    ("en:biscuits",           ("Snacks & munchies", "Biscuits", "Marie biscuits")),
    ("en:chocolates",         ("Snacks & munchies", "Chocolates", "Milk chocolate")),
    ("en:carbonated-drinks",  ("Beverages", "Soft drinks", "Cola")),
    ("en:teas",               ("Beverages", "Tea & coffee", "Tea leaves")),
    ("en:coffees",            ("Beverages", "Tea & coffee", "Instant coffee")),
    ("en:fruit-juices",       ("Beverages", "Juices", "Mixed fruit juice")),
    ("en:rice",               ("Grocery & staples", "Rice & grains", "Basmati rice")),
    ("en:legumes",            ("Grocery & staples", "Dals & pulses", "Toor dal")),
    ("en:flours",             ("Grocery & staples", "Atta & flours", "Whole wheat atta")),
    ("en:vegetable-oils",     ("Grocery & staples", "Edible oils", "Sunflower oil")),
    ("en:spices",             ("Grocery & staples", "Spices ground", "Garam masala")),
    ("en:instant-noodles",    ("Ready to eat", "Instant noodles", "Instant noodles")),
    ("en:sauces",             ("Sauces & condiments", "Sauces", "Tomato ketchup")),
    ("en:pickles",            ("Sauces & condiments", "Pickles", "Mango pickle")),
]


COVERAGE = Path(__file__).resolve().parent / "data" / "off_coverage.json"


def cache_path(tag: str) -> Path:
    return CACHE / f"{tag.replace(':', '_')}.json"


def salvage_from_coverage() -> int:
    """Recover the product samples the coverage probe already fetched.

    The Phase 1.0 probe stored up to 3 real products per category. Those were
    legitimately retrieved and are sitting on disk; discarding them and
    re-requesting from a rate-limited API would be both wasteful and rude.
    Written into the same cache the loader reads, so the two paths converge.
    """
    if not COVERAGE.exists():
        return 0
    data = json.loads(COVERAGE.read_text(encoding="utf-8"))
    CACHE.mkdir(parents=True, exist_ok=True)
    recovered = 0
    for cat in data.get("categories", []):
        samples = cat.get("samples") or []
        tag = cat.get("tag")
        if not samples or not tag or cache_path(tag).exists():
            continue
        cache_path(tag).write_text(json.dumps(samples), encoding="utf-8")
        recovered += len(samples)
    return recovered


def fetch(client: httpx.Client, tag: str) -> list[dict] | None:
    """Fetch one category. Returns None if throttled (caller should stop)."""
    params = {
        "categories_tags_en": tag,
        "countries_tags_en": "India",
        "fields": "code,product_name,brands,quantity,image_front_small_url",
        "page_size": PER_CATEGORY,
        "page": 1,
    }
    r = client.get(BASE, params=params, timeout=60)
    if r.status_code in (429, 502, 503, 504):
        return None
    r.raise_for_status()
    return r.json().get("products") or []


def usable(p: dict) -> bool:
    return bool((p.get("product_name") or "").strip()) and bool(
        (p.get("brands") or "").strip())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cached", action="store_true",
                    help="load from cache only, make no network calls")
    args = ap.parse_args()

    CACHE.mkdir(parents=True, exist_ok=True)

    print("Phase 1 Tier A — Open Food Facts (India)")
    salvaged = salvage_from_coverage()
    if salvaged:
        print(f"  salvage: {salvaged} products recovered from the coverage probe")

    cached = {t for t, _ in MAPPING if cache_path(t).exists()}
    missing = [t for t, _ in MAPPING if t not in cached]
    print(f"  cached : {len(cached)}/{len(MAPPING)} categories")

    if missing and not args.cached:
        print(f"  fetch  : {len(missing)} missing, {PACE_S}s pacing "
              f"(~{len(missing) * PACE_S / 60:.1f} min)")
        client = httpx.Client(headers={"User-Agent": UA,
                                       "Accept": "application/json"},
                             follow_redirects=True)
        for i, tag in enumerate(missing):
            if i:
                time.sleep(PACE_S)
            try:
                prods = fetch(client, tag)
            except Exception as exc:
                print(f"    !! {tag}: {type(exc).__name__} — stopping fetch")
                break
            if prods is None:
                print(f"    !! {tag}: throttled — stopping fetch cleanly.")
                print("       Re-run later; cached categories are kept.")
                break
            cache_path(tag).write_text(json.dumps(prods), encoding="utf-8")
            good = sum(1 for p in prods if usable(p))
            print(f"    ok {tag:<24} {len(prods):>3} fetched, {good:>3} usable")
    elif missing:
        print(f"  skip   : {len(missing)} uncached (--cached)")

    # ---- load everything cached into Postgres ------------------------------
    leaf_lookup: dict[tuple[str, str, str], int] = {}
    inserted = skipped = 0
    with get_conn() as conn:
        for row in conn.execute(
                "SELECT leaf_id, l1, l2, leaf_name FROM leaf").fetchall():
            leaf_lookup[(row[1], row[2], row[3])] = row[0]

        for tag, path in MAPPING:
            cp = cache_path(tag)
            if not cp.exists():
                continue
            leaf_id = leaf_lookup.get(path)
            if leaf_id is None:
                print(f"    !! {tag}: leaf {path} not in taxonomy — skipped")
                continue

            for p in json.loads(cp.read_text(encoding="utf-8")):
                if not usable(p):
                    skipped += 1
                    continue
                name = (p.get("product_name") or "").strip()[:180]
                brand = (p.get("brands") or "").split(",")[0].strip()[:80]
                qty = (p.get("quantity") or "").strip()[:40] or None
                img = (p.get("image_front_small_url") or "").strip() or None
                code = (p.get("code") or "").strip()
                url = f"https://world.openfoodfacts.org/product/{code}" if code else None

                cur = conn.execute(
                    """
                    INSERT INTO product (leaf_id, name, brand, quantity,
                                         price_paise, image_ref, provenance,
                                         price_provenance, source_url)
                    VALUES (%s, %s, %s, %s, NULL, %s, 'REAL_OFF', 'SYNTHETIC', %s)
                    ON CONFLICT (leaf_id, name, quantity) DO UPDATE SET
                        brand      = EXCLUDED.brand,
                        image_ref  = EXCLUDED.image_ref,
                        source_url = EXCLUDED.source_url
                    """,
                    (leaf_id, name, brand, qty, img, url),
                )
                inserted += cur.rowcount

        total = conn.execute(
            "SELECT count(*) FROM product WHERE provenance = 'REAL_OFF'"
        ).fetchone()[0]
        leaves_with = conn.execute(
            "SELECT count(DISTINCT leaf_id) FROM product WHERE provenance='REAL_OFF'"
        ).fetchone()[0]

    print(f"\n  loaded : {inserted} rows written, {skipped} skipped "
          f"(missing name or brand)")
    print(f"  total  : {total} REAL_OFF products across {leaves_with} leaves")
    print("  note   : prices are NOT from OFF — generated separately and "
          "flagged price_provenance='SYNTHETIC'")
    return 0


if __name__ == "__main__":
    sys.exit(main())
