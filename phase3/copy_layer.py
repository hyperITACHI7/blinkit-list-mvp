"""Phase 3 §7.5 — the copy layer.

The one place a model touches the user-facing product, and it is bounded to
phrasing a line whose CONTENT was already decided by the ranker. Offline,
batched, cached forever. Page loads never call Groq.

Two structural guards, neither of them a prompt instruction:

  1. The copy must contain the leaf name VERBATIM. A model that drifts onto a
     different product fails the check and falls back to a template.
  2. The copy must contain NO DIGITS. This structurally prevents invented
     prices — it is enforced by a CHECK constraint on the table, so a bad row
     cannot be written even if this code is bypassed.

Cache key includes leaf_name_hash (edgecaseMVP.md 3.5): the spec keyed
(leaf_id, reason_code), but a rename would leave stale copy whose verbatim-name
validation had ALREADY passed, so nothing would catch it.

    python copy_layer.py            # generate missing copy
    python copy_layer.py --offline  # templates only, no LLM
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys

import p3config
from db import get_conn

TEMPLATES = {
    "occasion_gap": "Most lists like this include {leaf}.",
    "never_tried": "You've not tried {leaf} yet.",
}

SYSTEM = (
    "You write ONE short line explaining why a grocery item is being suggested. "
    "Rules, all mandatory: the line MUST contain the item name exactly as given; "
    "never use digits or numerals; never mention price, discounts or urgency; "
    "under eighty characters; plain and factual, never salesy. "
    "CRITICAL: the line must be OCCASION-NEUTRAL. It will be reused for a dish, "
    "a weekly shop and a party alike, so never write 'party', 'celebration', "
    "'special occasion', 'festive' or any similar word. "
    "Return ONE strict JSON object, not an array, not prose."
)

# The first version of this prompt merely *described* what each reason code
# meant. The model echoed those descriptions back verbatim — "it is commonly
# needed for this kind of occasion" — with no item name in them, so every line
# failed the verbatim-name guard and 138 of 138 fell back to templates. The
# worked example is what fixed it: showing the shape is not the same as
# describing it.
USER_TEMPLATE = """Return ONE JSON object mapping each "id|reason" to one line.

Example input:
  7|occasion_gap|Paper napkins
  9|never_tried|Green tea

Example output:
{{"7|occasion_gap": "Most lists like this include Paper napkins.",
 "9|never_tried": "You've not tried Green tea yet."}}

occasion_gap = commonly needed for this kind of occasion.
never_tried  = the shopper has never bought it before.

Now do these:
{listing}"""


def _extract_map(content: str) -> dict:
    """Tolerate both shapes the model actually returns.

    A bare `\\{{.*\\}}` regex fails on `[{{...}}, {{...}}]` — it spans the array
    elements and produces invalid JSON. Try the array first, then the object.
    """
    for pattern in (r"\[.*\]", r"\{.*\}"):
        m = re.search(pattern, content, re.S)
        if not m:
            continue
        try:
            data = json.loads(m.group(0))
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict):
            return data
        if isinstance(data, list):          # [{k: v}, {k: v}]
            merged = {}
            for item in data:
                if isinstance(item, dict):
                    merged.update(item)
            return merged
    return {}


def name_hash(leaf_name: str) -> str:
    return hashlib.sha256(leaf_name.strip().lower().encode()).hexdigest()[:16]


# Copy is cached per (leaf, reason_code) — deliberately occasion-agnostic — so
# the SAME line is reused for a dish, a weekly shop and a party. Occasion-
# specific wording therefore produces nonsense like "Most party lists include
# Rajma." on a rajma recipe. Caught in the Phase 3 demo, not by a test.
#
# Design Goal 6 is structural safety over instructed safety: the prompt asks
# for neutrality AND this check enforces it, because a prompt instruction is
# only as reliable as the model.
_OCCASION_WORDS = re.compile(
    r"\b(part(y|ies)|celebrat\w*|festiv\w*|special occasion\w*|birthday|"
    r"wedding|holiday|guests?|gathering)\b", re.I)


def validate(text: str, leaf_name: str) -> str | None:
    """Return cleaned copy, or None if it fails a structural guard."""
    if not text:
        return None
    t = " ".join(text.strip().split()).strip('"')
    if len(t) > p3config.COPY_MAX_CHARS:
        return None
    if re.search(r"\d", t):
        return None                       # no digits, ever
    if leaf_name.lower() not in t.lower():
        return None                       # must name the actual leaf
    if _OCCASION_WORDS.search(t):
        return None                       # must stay occasion-neutral
    return t


def template_for(reason_code: str, leaf_name: str) -> str:
    return TEMPLATES[reason_code].format(leaf=leaf_name)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--batch", type=int, default=10)
    args = ap.parse_args()

    with get_conn() as conn:
        # Only leaves that can actually be suggested need copy.
        leaves = conn.execute(
            """
            SELECT DISTINCT l.leaf_id, l.leaf_name
            FROM leaf l
            JOIN occasion_leaf ol USING (leaf_id)
            WHERE ol.status IN ('auto_accept','human_confirmed')
              AND NOT l.sensitive AND NOT l.ubiquitous AND l.servable
            ORDER BY l.leaf_id
            """).fetchall()

        wanted = [(lid, nm, rc) for lid, nm in leaves
                  for rc in p3config.REASON_CODES]
        have = {(r[0], r[1], r[2]) for r in conn.execute(
            "SELECT leaf_id, reason_code, leaf_name_hash FROM nudge_copy").fetchall()}
        todo = [(lid, nm, rc) for lid, nm, rc in wanted
                if (lid, rc, name_hash(nm)) not in have]

        print("Phase 3 — copy layer")
        print(f"  suggestable leaves : {len(leaves)}")
        print(f"  copy needed        : {len(todo)}")
        if not todo:
            print("  nothing to do — cache current.")
            return 0

        generated: dict[tuple[int, str], str] = {}
        if not args.offline:
            import config as p1config
            p1config.add_parent_to_path()
            try:
                from phase0.llm.groq_client import GroqClient, QuotaExhausted
                client = GroqClient()
                for i in range(0, len(todo), args.batch):
                    chunk = todo[i:i + args.batch]
                    listing = "\n".join(
                        f'  {lid}|{rc}|{nm}' for lid, nm, rc in chunk)
                    user = USER_TEMPLATE.format(listing=listing)
                    try:
                        content, _ = client.chat(
                            [{"role": "system", "content": SYSTEM},
                             {"role": "user", "content": user}],
                            max_tokens=900,
                            temperature=p1config.GROQ_TEMPERATURE)
                    except QuotaExhausted:
                        print("  !! quota exhausted — templates for the rest")
                        break
                    except Exception as exc:
                        print(f"  !! batch failed ({type(exc).__name__})")
                        continue
                    data = _extract_map(content)
                    if not data:
                        # 6.2 — never silently trust a partial parse.
                        continue
                    for k, v in data.items():
                        if "|" not in str(k):
                            continue
                        a, _, b = str(k).partition("|")
                        try:
                            generated[(int(a), b)] = str(v)
                        except ValueError:
                            continue
                    print(f"  .. batch {i // args.batch + 1}: {len(data)} lines")
            except SystemExit as exc:
                print(f"  !! Groq unavailable ({exc}) — templates only")

        n_groq = n_tpl = 0
        for lid, nm, rc in todo:
            raw = generated.get((lid, rc))
            text = validate(raw, nm) if raw else None
            source = "groq" if text else "template"
            if not text:
                text = template_for(rc, nm)
                n_tpl += 1
            else:
                n_groq += 1
            conn.execute(
                """
                INSERT INTO nudge_copy (leaf_id, reason_code, leaf_name_hash,
                                        copy_text, source)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (leaf_id, reason_code, leaf_name_hash)
                DO UPDATE SET copy_text = EXCLUDED.copy_text,
                              source = EXCLUDED.source,
                              generated_at = now()
                """, (lid, rc, name_hash(nm), text, source))

        total, groq_rows = conn.execute(
            "SELECT count(*), count(*) FILTER (WHERE source='groq') FROM nudge_copy"
        ).fetchone()

    print(f"\n  written  : {n_groq} from Groq, {n_tpl} template fallback")
    print(f"  cache    : {total} rows ({groq_rows} groq / {total - groq_rows} template)")
    return 0


def get_copy(conn, leaf_id: int, leaf_name: str, reason_code: str) -> str:
    """Runtime read. Never calls Groq — falls back to a template on a miss."""
    row = conn.execute(
        "SELECT copy_text FROM nudge_copy "
        "WHERE leaf_id = %s AND reason_code = %s AND leaf_name_hash = %s",
        (leaf_id, reason_code, name_hash(leaf_name))).fetchone()
    return row[0] if row else template_for(reason_code, leaf_name)


if __name__ == "__main__":
    sys.exit(main())
