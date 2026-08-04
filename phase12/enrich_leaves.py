"""Phase 12 ingestion — precompute inferred SEARCH metadata, once, per leaf.

WHY THIS RUNS AT BUILD TIME AND NOT PER REQUEST
------------------------------------------------
The need engine turns "I'm going trekking" into concepts like "mosquito
repellent" and "electrolyte drink". Something then has to know that the leaf
`Odomos cream`-shaped row IS a mosquito repellent, and that a microfibre cloth
is reachable from "clean my laptop screen".

That knowledge could be rediscovered by a model on every request. It should
not be: it does not change between requests, it costs a call each time, and a
free-tier model asked to do it under latency pressure does it worse. So it is
derived ONCE here and stored (§9).

WHAT THIS IS ALLOWED TO WRITE
-----------------------------
Inferred retrieval metadata only. The table it writes to has no column for
compatibility, ingredients, sizes or specifications, so a factual claim has
nowhere to land even if the model produces one (schema_phase12.sql).

The prompt asks for "how someone might search for this", never "what is this
made of". Where the model returns something factual-sounding anyway, it lands
in a search field and is scored as a hint, not rendered as a fact.

IDEMPOTENCY (§34)
-----------------
Every row records a hash of the FACTUAL input that produced it
(l1|l2|leaf_name|synonyms|PROMPT_VERSION). A second run recomputes the hash
and skips every leaf whose facts have not moved, so re-running is a no-op
rather than a re-spend. Bump PROMPT_VERSION to force a full rebuild.

    python enrich_leaves.py             # fill gaps, skip unchanged
    python enrich_leaves.py --offline   # deterministic, no Groq at all
    python enrich_leaves.py --force     # re-derive everything
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
import time

import p12config
import jsonsafe
import config as p1config
from db import get_conn

# Bump to invalidate every stored row. Part of the hash, so bumping it is
# exactly equivalent to every leaf's facts having changed.
PROMPT_VERSION = "p12-enrich-2"

# 6, not 8. A batch of 8 rich rows measured at ~1200 completion tokens, close
# enough to the cap that a slightly wordier batch truncates mid-object — and a
# truncated batch costs all of its leaves, not one. Smaller batches with
# headroom are cheaper than retries.
BATCH = 6
MAX_TOKENS = 1800

ENRICH_SYSTEM = (
    "You write SEARCH METADATA for a grocery/quick-commerce catalogue. For "
    "each numbered category you are given, describe how a shopper might "
    "SEARCH for it and what they would be trying to accomplish.\n"
    "Return STRICT JSON only, no prose, no markdown.\n"
    'Shape: {"rows": [{"n": <number>, "generic_type": "<short noun phrase>", '
    '"aliases": [...], "functional_needs": [...], "problems_solved": [...], '
    '"common_contexts": [...], "occasion_tags": [...], '
    '"search_terms": [...]}]}\n'
    "\n"
    "Field meanings:\n"
    "  generic_type     the plain category-neutral name for the thing\n"
    "  aliases          other everyday names for it (Indian English or common "
    "Hindi transliteration welcome)\n"
    "  functional_needs the NEED it serves, as a short phrase "
    '("hydration", "device charging", "dust removal")\n'
    "  problems_solved  the PROBLEM it fixes, as a short phrase "
    '("phone dies while travelling", "tangled cables")\n'
    "  common_contexts  where it plausibly gets used "
    '("travel", "desk", "car interior", "exam week")\n'
    "  occasion_tags    occasions it plausibly belongs to, or [] if none fit\n"
    "  search_terms     literal phrases a shopper might type to reach it\n"
    "\n"
    "RULES:\n"
    "- Aim for 4 entries per list (minimum 2, maximum 6). Short lowercase "
    "phrases, no sentences.\n"
    "- problems_solved must describe the SITUATION THAT GOES WRONG without "
    "it, not the activity it is used in. \"phone dies on long drives\" is a "
    "problem; \"charging\" is not.\n"
    "- common_contexts must be places or situations, not shelf names.\n"
    "- NEVER state a factual specification: no brand, no compatibility, no "
    "ingredient, no size, no material, no dietary or medical claim. If you "
    "are unsure whether something is a fact or a search phrase, leave it out.\n"
    "- Only strong, realistic relationships. A product that is loosely "
    "connected to a context does not belong in it.\n"
    "- Return one row per input number, in order.\n"
    "\n"
    "Worked example of the depth expected — input:\n"
    "1. Microfibre cloth — shelf: Automotive > Car care (also called: "
    "car cleaning cloth, duster cloth)\n"
    "Output row:\n"
    '{"n": 1, "generic_type": "microfibre cleaning cloth", '
    '"aliases": ["microfiber towel", "duster cloth", "cleaning rag", '
    '"polishing cloth"], '
    '"functional_needs": ["dust removal", "surface cleaning", '
    '"screen cleaning", "streak free wiping"], '
    '"problems_solved": ["dusty dashboard", "smudged screen", '
    '"streaky glass", "grimy desk surface"], '
    '"common_contexts": ["car interior", "desk", "home cleaning", '
    '"electronics care"], '
    '"occasion_tags": ["spring cleaning", "road trip prep"], '
    '"search_terms": ["microfibre cloth", "cleaning cloth for laptop", '
    '"car duster", "screen wipe cloth"]}\n'
    "Note what that example does NOT claim: no fibre percentage, no size, no "
    "brand, and no assertion that it is safe for any particular screen. Those "
    "are facts. Everything it does claim is a way of SEARCHING."
)

_STRIP = re.compile(r"[^a-z0-9 &'/-]+")


def _clean_terms(vals, limit: int = 8) -> list[str]:
    """Short lowercase phrases only. Anything sentence-shaped is a model
    misreading the field and is dropped rather than stored."""
    out: list[str] = []
    seen: set[str] = set()
    for v in vals if isinstance(vals, list) else []:
        t = _STRIP.sub(" ", str(v).lower()).strip()
        t = " ".join(t.split())
        if not t or len(t) > 44 or len(t.split()) > 6:
            continue
        if t in seen:
            continue
        seen.add(t)
        out.append(t)
        if len(out) >= limit:
            break
    return out


def _fact_hash(l1: str, l2: str, name: str, syns: list[str]) -> str:
    payload = "|".join([PROMPT_VERSION, l1, l2, name,
                        ",".join(sorted(s.lower() for s in (syns or [])))])
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]


def _search_doc(name: str, l1: str, l2: str, syns: list[str], e: dict) -> str:
    """The flattened retrieval document.

    The FACTUAL fields go in first and are repeated implicitly by being the
    leaf's own words — that keeps a plain product-name search (the "Coke Zero"
    case, §12) ranking on real identity rather than on inferred tags.
    """
    parts = [name, l1, l2, " ".join(syns or []),
             e.get("generic_type", ""),
             " ".join(e.get("aliases", [])),
             " ".join(e.get("functional_needs", [])),
             " ".join(e.get("problems_solved", [])),
             " ".join(e.get("common_contexts", [])),
             " ".join(e.get("occasion_tags", [])),
             " ".join(e.get("search_terms", []))]
    return " ".join(p for p in parts if p).lower()


def offline_enrichment(name: str, l1: str, l2: str, syns: list[str]) -> dict:
    """Deterministic enrichment from the FACTS alone — no model.

    Not a stub. It carries the leaf's own path and authored synonyms into the
    search document, which is most of the retrieval win on its own: before
    Phase 12 nothing indexed `l2` as searchable text at all. `--offline` is
    therefore a usable mode, and it is also the per-leaf fallback whenever a
    Groq batch fails, so a quota blip degrades rows instead of losing them.
    """
    return {
        "generic_type": name.lower(),
        "aliases": _clean_terms(syns),
        "functional_needs": [],
        "problems_solved": [],
        "common_contexts": _clean_terms([l2, l1]),
        "occasion_tags": [],
        "search_terms": _clean_terms([name] + list(syns or [])),
        "source": "DERIVED",
    }


def _ask(client, batch: list[tuple]) -> dict[int, dict]:
    """One Groq call for up to BATCH leaves. Returns {n: enrichment}."""
    lines = []
    for n, (_lid, l1, l2, name, syns) in enumerate(batch, start=1):
        syn = f" (also called: {', '.join(syns[:6])})" if syns else ""
        lines.append(f"{n}. {name} — shelf: {l1} > {l2}{syn}")
    content, _ = client.chat(
        [{"role": "system", "content": ENRICH_SYSTEM},
         {"role": "user", "content": "\n".join(lines)}],
        max_tokens=MAX_TOKENS, temperature=p1config.GROQ_TEMPERATURE)

    data = jsonsafe.loads(content)
    if not data:
        return {}
    rows = data.get("rows")
    if not isinstance(rows, list):
        return {}

    out: dict[int, dict] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        try:
            n = int(row.get("n"))
        except (TypeError, ValueError):
            continue
        if not (1 <= n <= len(batch)):
            continue
        gt = _clean_terms([row.get("generic_type")], limit=1)
        if not gt:
            continue                      # no usable generic type -> no row
        out[n] = {
            "generic_type": gt[0],
            "aliases": _clean_terms(row.get("aliases"), 6),
            "functional_needs": _clean_terms(row.get("functional_needs"), 5),
            "problems_solved": _clean_terms(row.get("problems_solved"), 5),
            "common_contexts": _clean_terms(row.get("common_contexts"), 6),
            "occasion_tags": _clean_terms(row.get("occasion_tags"), 5),
            "search_terms": _clean_terms(row.get("search_terms"), 8),
            "source": "LLM_INFERRED",
        }
    return out


def _store(conn, leaf_id: int, l1, l2, name, syns, e: dict, fh: str) -> None:
    conn.execute(
        """
        INSERT INTO leaf_enrichment
            (leaf_id, generic_type, aliases, functional_needs, problems_solved,
             common_contexts, occasion_tags, search_terms, source, source_hash,
             taxonomy_version, search_doc, enriched_at)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s, now())
        ON CONFLICT (leaf_id) DO UPDATE SET
            generic_type = EXCLUDED.generic_type,
            aliases = EXCLUDED.aliases,
            functional_needs = EXCLUDED.functional_needs,
            problems_solved = EXCLUDED.problems_solved,
            common_contexts = EXCLUDED.common_contexts,
            occasion_tags = EXCLUDED.occasion_tags,
            search_terms = EXCLUDED.search_terms,
            source = EXCLUDED.source,
            source_hash = EXCLUDED.source_hash,
            taxonomy_version = EXCLUDED.taxonomy_version,
            search_doc = EXCLUDED.search_doc,
            enriched_at = now()
        """,
        (leaf_id, e["generic_type"], e["aliases"], e["functional_needs"],
         e["problems_solved"], e["common_contexts"], e["occasion_tags"],
         e["search_terms"], e["source"], fh, p1config.TAXONOMY_VERSION,
         _search_doc(name, l1, l2, syns, e)))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true",
                    help="deterministic enrichment from the facts, no Groq")
    ap.add_argument("--force", action="store_true",
                    help="re-derive every leaf even if its hash is unchanged")
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    with get_conn() as conn:
        leaves = conn.execute(
            "SELECT leaf_id, l1, l2, leaf_name, synonyms FROM leaf "
            "WHERE servable ORDER BY leaf_id").fetchall()
        have = {r[0]: r[1] for r in conn.execute(
            "SELECT leaf_id, source_hash FROM leaf_enrichment").fetchall()}

        todo = []
        for leaf_id, l1, l2, name, syns in leaves:
            fh = _fact_hash(l1, l2, name, syns or [])
            if not args.force and have.get(leaf_id) == fh:
                continue
            todo.append((leaf_id, l1, l2, name, list(syns or []), fh))
        if args.limit:
            todo = todo[:args.limit]

        print(f"  {len(leaves)} servable leaves, {len(todo)} need enrichment")
        if not todo:
            print("  OK    nothing to do — every leaf is current")
            return 0

        client = None
        if not args.offline:
            try:
                p1config.add_parent_to_path()
                from phase0.llm.groq_client import GroqClient
                client = GroqClient()
            except Exception as exc:
                print(f"  WARN  Groq unavailable ({type(exc).__name__}) — "
                      f"falling back to --offline for every leaf")

        n_llm = n_off = 0
        for i in range(0, len(todo), BATCH):
            chunk = todo[i:i + BATCH]
            got: dict[int, dict] = {}
            if client is not None:
                try:
                    got = _ask(client, [c[:5] for c in chunk])
                except Exception as exc:
                    # A failed batch degrades to deterministic rows rather
                    # than aborting the run — the same "keep working through
                    # a quota blip" discipline chat.py's classify() keeps.
                    print(f"    batch {i // BATCH}: {type(exc).__name__} — "
                          f"offline for these {len(chunk)}")
            for n, (leaf_id, l1, l2, name, syns, fh) in enumerate(chunk, start=1):
                e = got.get(n)
                if e:
                    n_llm += 1
                else:
                    e = offline_enrichment(name, l1, l2, syns)
                    n_off += 1
                _store(conn, leaf_id, l1, l2, name, syns, e, fh)
            done = min(i + BATCH, len(todo))
            print(f"    {done}/{len(todo)}", end="\r", flush=True)
            if client is not None and done < len(todo):
                time.sleep(0.2)          # gentle on the free tier

        total, = conn.execute("SELECT count(*) FROM leaf_enrichment").fetchone()
        llm_total, = conn.execute(
            "SELECT count(*) FROM leaf_enrichment WHERE source = 'LLM_INFERRED'"
        ).fetchone()

    print(f"\n  OK    enriched {n_llm} via model, {n_off} deterministically")
    print(f"        leaf_enrichment: {total} rows, {llm_total} model-derived")
    return 0


if __name__ == "__main__":
    sys.exit(main())
