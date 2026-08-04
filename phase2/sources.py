"""Phase 2 — the four independent sources (§6.3).

Every proposal from every source goes through the SAME resolver
(build/resolve.py) before it can become a vote. That resolver is
threshold-gated, so a term with no leaf above the floor produces zero rows.

This is the fix for edgecaseMVP.md C1: the architecture's fuzzy fallback was
`ORDER BY vec <=> :proposed_vec LIMIT 1` with no distance threshold, meaning
it ALWAYS returned the nearest leaf however distant. Every hallucination
became a legitimate-looking vote, silently. `resolve()` refuses below its
floors and reports HOW it matched, which the gate then uses to detect
correlated sources (C2).
"""

from __future__ import annotations

import json
import re

import p2config
from resolve import normalise, resolve   # noqa: E402  (path set by p2config)


# ---------------------------------------------------------------------------
# vote recording — the single choke point
# ---------------------------------------------------------------------------
def cast_vote(conn, occasion_id: int, term: str, source: str,
              confidence: float, embedder=None) -> str | None:
    """Resolve a proposed term to a leaf and record one vote.

    Returns the match_kind, or None if the term did not resolve — which is
    the structural hallucination filter doing its job.
    """
    res = resolve(conn, term, embedder=embedder)
    if not res.resolved:
        return None

    conn.execute(
        """
        INSERT INTO occasion_source_vote
            (occasion_id, leaf_id, source, confidence, raw_text, match_kind)
        VALUES (%s, %s, %s, %s, %s, %s)
        ON CONFLICT (occasion_id, leaf_id, source) DO UPDATE SET
            confidence = GREATEST(occasion_source_vote.confidence, EXCLUDED.confidence),
            match_kind = EXCLUDED.match_kind
        """,
        (occasion_id, res.leaf_id, source,
         round(confidence * res.confidence, 4), term[:200], res.match_kind),
    )
    return res.match_kind


# ---------------------------------------------------------------------------
# S1 — authored recipe ingredient lists (highest accuracy)
# ---------------------------------------------------------------------------
def run_s1(conn, occasions: dict[str, int], embedder=None) -> dict:
    """Dish -> ingredients. Ingredient lists are ground truth: a cook wrote
    them, they were not inferred. This is why S1 alone can auto-accept."""
    path = p2config.DATA / "recipes.csv"
    stats = {"proposed": 0, "resolved": 0, "unmatched": []}

    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or line.startswith("dish,"):
            continue
        dish, _, ing = line.partition(",")
        occ_id = occasions.get(normalise(dish))
        if occ_id is None:
            continue
        for term in (t.strip() for t in ing.split("|") if t.strip()):
            stats["proposed"] += 1
            # Ingredients are stated requirements, so confidence is high.
            kind = cast_vote(conn, occ_id, term, "S1_recipe", 0.95, embedder)
            if kind:
                stats["resolved"] += 1
            else:
                stats["unmatched"].append(f"{dish}:{term}")
    return stats


# ---------------------------------------------------------------------------
# S5 — authored occasion lists (events, where no ground truth exists)
# ---------------------------------------------------------------------------
def run_s5(conn, occasions: dict[str, int], embedder=None) -> dict:
    """Hand-written lists for occasions S1 cannot reach.

    Same standing as S1: an authored list is a *stated requirement*, not an
    inference, so it auto-accepts alone. Deliberately narrow — only the
    occasions that block the build. See data/event_lists.csv for why, and for
    the note on why these lists are NOT copies of core_items.csv.
    """
    path = p2config.DATA / "event_lists.csv"
    stats = {"proposed": 0, "resolved": 0, "occasions": 0, "unmatched": []}
    if not path.exists():
        return stats

    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or line.startswith("occasion,"):
            continue
        occ, _, items = line.partition(",")
        occ_id = occasions.get(normalise(occ))
        if occ_id is None:
            continue
        stats["occasions"] += 1
        for term in (t.strip() for t in items.split("|") if t.strip()):
            stats["proposed"] += 1
            if cast_vote(conn, occ_id, term, "S5_authored", 0.95, embedder):
                stats["resolved"] += 1
            else:
                stats["unmatched"].append(f"{occ}:{term}")
    return stats


# ---------------------------------------------------------------------------
# S2 — Groq, offline, batched (events and situations)
# ---------------------------------------------------------------------------
S2_SYSTEM = (
    "You list the grocery items an Indian household would need for a given "
    "occasion. Return STRICT JSON only, no prose. Use common Indian grocery "
    "terms (English or common Hindi transliteration). 6-12 items each."
)


def run_s2(conn, rows: list[dict], embedder=None) -> dict:
    """LLM proposal. Broad coverage, individually unreliable — which is
    exactly why it needs a second source to auto-accept."""
    import config as p1config
    p1config.add_parent_to_path()
    stats = {"proposed": 0, "resolved": 0, "batches": 0, "failed": 0}

    try:
        from phase0.llm.groq_client import GroqClient, QuotaExhausted
        client = GroqClient()
    except Exception as exc:
        print(f"    !! S2 unavailable ({type(exc).__name__}) — skipping")
        return stats

    for i in range(0, len(rows), p2config.S2_BATCH):
        chunk = rows[i:i + p2config.S2_BATCH]
        listing = "\n".join(
            f'{r["occasion_id"]}. {r["canonical_name"]} ({r["kind"]})'
            for r in chunk)
        user = ('Return JSON: {"<id>": ["item", "item", ...]}\n\n' + listing)
        try:
            content, _ = client.chat(
                [{"role": "system", "content": S2_SYSTEM},
                 {"role": "user", "content": user}],
                max_tokens=1500, temperature=p1config.GROQ_TEMPERATURE)
        except QuotaExhausted:
            print("    !! S2 quota exhausted — stopping cleanly")
            break
        except Exception as exc:
            print(f"    !! S2 batch failed ({type(exc).__name__})")
            stats["failed"] += 1
            continue

        m = re.search(r"\{.*\}", content, re.S)
        if not m:
            stats["failed"] += 1
            continue
        try:
            data = json.loads(m.group(0))
        except json.JSONDecodeError:
            stats["failed"] += 1
            continue

        stats["batches"] += 1
        for k, items in data.items():
            try:
                occ_id = int(k)
            except (TypeError, ValueError):
                continue
            for term in (items or [])[:14]:
                if not isinstance(term, str) or not term.strip():
                    continue
                stats["proposed"] += 1
                if cast_vote(conn, occ_id, term, "S2_llm", 0.75, embedder):
                    stats["resolved"] += 1
    return stats


# ---------------------------------------------------------------------------
# S3 — embedding association
# ---------------------------------------------------------------------------
def run_s3(conn, rows: list[dict], embedder, top_k: int = 8) -> dict:
    """Nearest leaves to the occasion phrase in vector space.

    Weakest of the four and known to be noisy on function words. Kept because
    it is cheap and genuinely different in kind — but the gate refuses to
    treat it as independent of a fuzzy-resolved vote (C2).
    """
    stats = {"proposed": 0, "resolved": 0}
    for r in rows:
        text = f'{r["canonical_name"]}, {r["kind"]}'
        vec = embedder.encode(text, normalize_embeddings=True)
        lit = "[" + ",".join(f"{x:.6f}" for x in vec.tolist()) + "]"
        near = conn.execute(
            """
            SELECT l.leaf_id, 1 - (e.vec <=> %s::vector) AS cos
            FROM leaf_embedding e JOIN leaf l USING (leaf_id)
            WHERE NOT l.sensitive
            ORDER BY e.vec <=> %s::vector
            LIMIT %s
            """, (lit, lit, top_k)).fetchall()
        for leaf_id, cos in near:
            cos = float(cos)
            stats["proposed"] += 1
            if cos < 0.25:            # below this it is noise, not association
                continue
            conn.execute(
                """
                INSERT INTO occasion_source_vote
                    (occasion_id, leaf_id, source, confidence, raw_text, match_kind)
                VALUES (%s, %s, 'S3_embed', %s, %s, 'embedding')
                ON CONFLICT (occasion_id, leaf_id, source) DO UPDATE SET
                    confidence = GREATEST(occasion_source_vote.confidence,
                                          EXCLUDED.confidence)
                """, (r["occasion_id"], leaf_id, round(cos, 4), text[:200]))
            stats["resolved"] += 1
    return stats


# ---------------------------------------------------------------------------
# S4 — co-occurrence in the parent project's mined corpus
# ---------------------------------------------------------------------------
def run_s4(conn, rows: list[dict], embedder=None) -> dict:
    """Mine the 9,957 real Blinkit review mentions for leaf terms appearing
    near an occasion word.

    Genuinely independent of S1-S3: it is real Indian user text, not a model,
    not a vector space, and not an authored list. Weak but honest.
    """
    stats = {"scanned": 0, "resolved": 0}
    leaves = conn.execute(
        "SELECT leaf_id, lower(leaf_name), synonyms FROM leaf WHERE NOT sensitive"
    ).fetchall()
    terms: list[tuple[int, str]] = []
    for leaf_id, name, syn in leaves:
        terms.append((leaf_id, name))
        for s in (syn or []):
            if len(s) >= 4:                     # short tokens match everything
                terms.append((leaf_id, s.lower()))

    for r in rows:
        needles = [r["phrase"]] + list(r.get("aliases") or [])
        clause = " OR ".join(["lower(text) LIKE %s"] * len(needles))
        rows_txt = conn.execute(
            f"SELECT lower(text) FROM public.raw_mentions WHERE {clause} LIMIT 400",
            tuple(f"%{n}%" for n in needles)).fetchall()
        if not rows_txt:
            continue
        stats["scanned"] += len(rows_txt)

        hits: dict[int, int] = {}
        for (txt,) in rows_txt:
            for leaf_id, term in terms:
                if term in txt:
                    hits[leaf_id] = hits.get(leaf_id, 0) + 1

        for leaf_id, n in hits.items():
            if n < 2:                            # one mention is noise
                continue
            conf = min(0.7, 0.3 + 0.05 * n)
            conn.execute(
                """
                INSERT INTO occasion_source_vote
                    (occasion_id, leaf_id, source, confidence, raw_text, match_kind)
                VALUES (%s, %s, 'S4_corpus', %s, %s, 'exact')
                ON CONFLICT (occasion_id, leaf_id, source) DO UPDATE SET
                    confidence = GREATEST(occasion_source_vote.confidence,
                                          EXCLUDED.confidence)
                """, (r["occasion_id"], leaf_id, round(conf, 4),
                      f"co-occurrence n={n}"))
            stats["resolved"] += 1
    return stats
