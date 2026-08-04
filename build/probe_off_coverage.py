"""Phase 1.0 gate — Open Food Facts coverage for India (architecture §5.6).

'Do not write the rest of Phase 1 before this number exists.'

OFF is crowd-sourced, so Indian coverage is uneven and must be measured, not
assumed. This probe uses the public read API (free, no auth, ODbL) rather
than the multi-GB bulk dump, because the question here is only *how many*
products exist per category — a count, not a corpus.

    python probe_off_coverage.py

Outcome decides Phase 1's shape:
  good coverage -> Tier A (real OFF products) is the spine, Tier C a patch
  thin coverage -> invert: Tier C (synthetic) primary, honesty badging louder
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import httpx

OUT = Path(__file__).resolve().parent / "data" / "off_coverage.json"
BASE = "https://world.openfoodfacts.org/api/v2/search"
UA = "DiscoveryEngineMVP/0.1 (academic case study; contact via project repo)"

# Probed against the survey's own category vocabulary plus the leaf-level
# terms the demo actually needs. OFF categories are its own taxonomy, so
# these are search terms, not assumed tag names.
PROBES = [
    ("Dairy",        "en:milks"),
    ("Dairy",        "en:yogurts"),
    ("Dairy",        "en:cheeses"),
    ("Dairy",        "en:butters"),
    ("Snacks",       "en:salty-snacks"),
    ("Snacks",       "en:biscuits"),
    ("Snacks",       "en:chocolates"),
    ("Snacks",       "en:chips-and-fries"),
    ("Beverages",    "en:carbonated-drinks"),
    ("Beverages",    "en:teas"),
    ("Beverages",    "en:coffees"),
    ("Beverages",    "en:fruit-juices"),
    ("Staples",      "en:flours"),
    ("Staples",      "en:rice"),
    ("Staples",      "en:legumes"),
    ("Staples",      "en:vegetable-oils"),
    ("Staples",      "en:spices"),
    ("Staples",      "en:sugars"),
    ("Breakfast",    "en:breakfast-cereals"),
    ("Breakfast",    "en:breads"),
    ("Breakfast",    "en:jams"),
    ("Breakfast",    "en:honeys"),
    ("Ready to eat", "en:instant-noodles"),
    ("Ready to eat", "en:soups"),
    ("Condiments",   "en:sauces"),
    ("Condiments",   "en:pickles"),
]


# OFF rate-limits search hard. The first run of this probe fired ~5 req/s and
# 21 of 26 categories came back as errors, which would have produced a verdict
# from a quarter of the data. Pace at their documented search limit and retry.
PACE_S = 6.5
MAX_TRIES = 5


def probe(client: httpx.Client, tag: str, country: str) -> tuple[int, list[dict]]:
    """Return (total_count, up_to_3_samples) for a category tag in a country."""
    params = {
        "categories_tags_en": tag,
        "fields": "product_name,brands,quantity,image_front_small_url,code",
        "page_size": 3,
        "page": 1,
    }
    if country:                      # omit entirely rather than send empty
        params["countries_tags_en"] = country

    last = None
    for attempt in range(1, MAX_TRIES + 1):
        r = client.get(BASE, params=params, timeout=60)
        if r.status_code in (429, 502, 503, 504):
            last = f"HTTP {r.status_code}"
            wait = PACE_S * (2 ** attempt)
            print(f"    .. {tag} {last}, backing off {wait:.0f}s "
                  f"({attempt}/{MAX_TRIES})")
            time.sleep(wait)
            continue
        r.raise_for_status()
        body = r.json()
        return int(body.get("count", 0)), body.get("products", []) or []
    raise RuntimeError(last or "exhausted retries")


def usable(p: dict) -> bool:
    """A row we could actually put on a product tile."""
    return bool((p.get("product_name") or "").strip()) and bool(p.get("brands"))


def main() -> int:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    headers = {"User-Agent": UA, "Accept": "application/json"}

    client = httpx.Client(headers=headers, follow_redirects=True)
    try:
        # Warm-up must be a FILTERED query AND must tolerate throttling. An
        # unfiltered v2 search returns 503 (OFF rejects it as too expensive),
        # and a filtered one still 503s if a previous run burned the rate
        # limit. Both false negatives would have forced the entire catalogue
        # to Tier C on 2026-07-27.
        probe(client, "en:milks", "India")
    except Exception as exc:
        print(f"  FAIL  cannot reach Open Food Facts: {type(exc).__name__}: {exc}")
        print("        Phase 1 falls back to Tier C (synthetic) as primary.")
        return 2

    print("Phase 1.0 — Open Food Facts coverage probe (India)")
    print(f"Pacing {PACE_S}s between calls; ~{len(PROBES) * PACE_S / 60:.0f} min.\n")
    print(f"{'L1':<14}{'OFF category':<26}{'India':>8}  sample")
    print("-" * 88)

    rows, total_in, usable_samples = [], 0, 0
    for i, (l1, tag) in enumerate(PROBES):
        if i:
            time.sleep(PACE_S)
        try:
            n_in, samples = probe(client, tag, "India")
        except Exception as exc:
            print(f"{l1:<14}{tag:<26}{'ERR':>8}  {type(exc).__name__}: {exc}")
            rows.append({"l1": l1, "tag": tag, "india": None})
            continue

        good = [p for p in samples if usable(p)]
        usable_samples += len(good)
        sample = ""
        if good:
            p = good[0]
            sample = f"{(p.get('brands') or '')[:18]} — {(p.get('product_name') or '')[:34]}"

        print(f"{l1:<14}{tag:<26}{n_in:>8}  {sample}")
        rows.append({"l1": l1, "tag": tag, "india": n_in,
                     "usable_in_sample": len(good), "samples": good})
        total_in += n_in

    ok_rows = [r for r in rows if r.get("india") is not None]
    failed = len(rows) - len(ok_rows)
    with_any = [r for r in ok_rows if r["india"] > 0]
    with_20 = [r for r in ok_rows if r["india"] >= 20]

    print("-" * 88)
    print(f"\nCategories probed             : {len(ok_rows)}/{len(rows)}"
          f"{f'  ({failed} failed)' if failed else ''}")
    print(f"With >=1 Indian product       : {len(with_any)}")
    print(f"With >=20 Indian products     : {len(with_20)}")
    print(f"Total Indian products found   : {total_in:,}")
    print(f"Usable samples (name + brand) : {usable_samples}/{3 * len(ok_rows)}")

    # A verdict computed from partial data is worse than no verdict — the
    # first run of this probe lost 21 of 26 categories to rate limiting and
    # would still have printed a confident answer.
    if failed > 0.2 * len(rows):
        print(f"\nVERDICT: INCONCLUSIVE — {failed}/{len(rows)} categories failed.")
        print("  Too much missing data to decide Phase 1's shape. Re-run.")
        OUT.write_text(json.dumps(
            {"verdict": "INCONCLUSIVE", "failed": failed, "categories": rows},
            indent=2), encoding="utf-8")
        return 1

    # Decision rule, fixed in advance so the result cannot be rationalised.
    verdict = ("TIER_A_SPINE" if len(with_20) >= 0.6 * len(ok_rows) and total_in >= 2000
               else "TIER_A_PARTIAL" if len(with_any) >= 0.5 * len(ok_rows)
               else "TIER_C_PRIMARY")
    print(f"\nVERDICT: {verdict}")
    print({
        "TIER_A_SPINE":   "  Real OFF products carry the catalogue; synthetic is a thin patch.",
        "TIER_A_PARTIAL": "  Mixed. Real products where they exist, synthetic elsewhere —\n"
                          "  both badged. This is the expected case.",
        "TIER_C_PRIMARY": "  Coverage too thin. Synthetic products are primary and the\n"
                          "  honesty badging carries more weight (architecture §5.6).",
    }[verdict])

    OUT.write_text(json.dumps(
        {"verdict": verdict, "total_india": total_in, "categories": rows},
        indent=2), encoding="utf-8")
    print(f"\nWritten: {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
