"""Phase 2 — the agreement gate (§6.5).

Where the manual effort collapses. Score locally, auto-resolve the confident
ends, and send only the ambiguous middle to a human — the same pattern as the
parent project's phase2/nlp/gate.py.

    n_eff >= 2                         -> AUTO_ACCEPT
    n_eff == 1 and source is S1        -> AUTO_ACCEPT   (ingredient lists are ground truth)
    n_eff == 1 and sim >= threshold    -> AUTO_ACCEPT
    n_eff == 1 otherwise               -> REVIEW
    leaf.sensitive                     -> REJECT, regardless of vote count

THE C2 CORRECTION — why n_eff is not just len(sources)
------------------------------------------------------
The architecture counted distinct sources. But S3_embed *is* embedding
association, and after C1 the resolver's fuzzy fallback also matches by
embedding. So an S2 vote that only resolved via `match_kind='embedding'`
plus an S3_embed vote looked like two independent sources while being one
signal wearing two hats — exactly the failure the parent project caught in
its own triangulation logic (edge_case.md 1.4, one voice counted as two).

Independence is therefore computed, not assumed: if S3_embed is present AND
any other vote for the same pair resolved by embedding, they collapse to one.
"""

from __future__ import annotations

import p2config


def effective_sources(votes: list[dict]) -> tuple[int, str]:
    """Return (n_effective, note) after collapsing correlated sources."""
    srcs = {v["source"] for v in votes}
    n = len(srcs)

    has_s3 = "S3_embed" in srcs
    other_embed = any(v["source"] != "S3_embed" and v["match_kind"] == "embedding"
                      for v in votes)
    if has_s3 and other_embed:
        n -= 1
        return max(n, 1), "C2: S3 collapsed with an embedding-resolved vote"
    return n, ""


def decide(votes: list[dict], sensitive: bool) -> dict:
    """One (occasion, leaf) pair -> a gate decision."""
    if sensitive:
        # Not a scoring input. A sensitive leaf is excluded before any
        # inference, under any vote count (§6.5, H18).
        return {"status": "rejected", "strength": 0.0, "n_sources": len(votes),
                "n_effective": 0, "reason": "sensitive leaf — never suggested"}

    if not votes:
        return {"status": "rejected", "strength": 0.0, "n_sources": 0,
                "n_effective": 0, "reason": "no votes"}

    n_eff, note = effective_sources(votes)
    srcs = {v["source"] for v in votes}
    best = max(v["confidence"] for v in votes)

    # Strength drives ranking and the core/optional split. Agreement across
    # independent sources matters more than any single source's confidence.
    strength = min(1.0, best * (1.0 + 0.22 * (n_eff - 1)))

    if n_eff >= 2:
        status, reason = "auto_accept", f"{n_eff} independent sources"
    elif "S1_recipe" in srcs:
        status, reason = "auto_accept", "S1 recipe — ingredient lists are ground truth"
    elif "S5_authored" in srcs:
        # An authored list is a stated requirement, not an inference — the
        # same standing as an ingredient list, so the same rule applies.
        status, reason = "auto_accept", "S5 authored — stated requirement"
    elif best >= p2config.AUTO_ACCEPT_SIM:
        status, reason = "auto_accept", f"single source, confidence {best:.2f}"
    else:
        status, reason = "review", f"single source, confidence {best:.2f} — queued"

    if note:
        reason = f"{reason} ({note})"
    return {"status": status, "strength": round(strength, 4),
            "n_sources": len(votes), "n_effective": n_eff, "reason": reason}


def run_gate(conn) -> dict:
    """Apply the gate over every recorded vote. Idempotent."""
    rows = conn.execute(
        """
        SELECT v.occasion_id, v.leaf_id, v.source, v.confidence, v.match_kind,
               l.sensitive
        FROM occasion_source_vote v
        JOIN leaf l USING (leaf_id)
        ORDER BY v.occasion_id, v.leaf_id
        """).fetchall()

    grouped: dict[tuple[int, int], dict] = {}
    for occ, leaf, src, conf, kind, sens in rows:
        g = grouped.setdefault((occ, leaf), {"sensitive": sens, "votes": []})
        g["votes"].append({"source": src, "confidence": float(conf),
                           "match_kind": kind})

    tally = {"auto_accept": 0, "review": 0, "rejected": 0}
    for (occ, leaf), g in grouped.items():
        d = decide(g["votes"], g["sensitive"])
        tally[d["status"]] = tally.get(d["status"], 0) + 1
        conn.execute(
            """
            INSERT INTO occasion_leaf
                (occasion_id, leaf_id, strength, n_sources, n_effective,
                 status, reason)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (occasion_id, leaf_id) DO UPDATE SET
                strength    = EXCLUDED.strength,
                n_sources   = EXCLUDED.n_sources,
                n_effective = EXCLUDED.n_effective,
                -- never silently overwrite a human decision
                status      = CASE WHEN occasion_leaf.status = 'human_confirmed'
                                   THEN 'human_confirmed' ELSE EXCLUDED.status END,
                reason      = EXCLUDED.reason,
                decided_at  = now()
            """,
            (occ, leaf, d["strength"], d["n_sources"], d["n_effective"],
             d["status"], d["reason"]))

    tally["pairs"] = len(grouped)
    tally["votes"] = len(rows)
    return tally


def mark_ubiquitous(conn) -> int:
    """edgecaseMVP.md 2.3 — staple suppression.

    A leaf appearing in >40% of occasions (salt, oil, onion) is flagged
    ubiquitous and excluded from gap SUGGESTIONS, though it may still appear
    in a list. Without this every recipe suggests salt and the product is the
    "no bread in cart" machine the gating spike exists to detect.
    """
    n_occ = conn.execute(
        "SELECT count(*) FROM occasion").fetchone()[0] or 1
    conn.execute("UPDATE leaf SET ubiquitous = FALSE WHERE ubiquitous")
    cur = conn.execute(
        """
        UPDATE leaf SET ubiquitous = TRUE
        WHERE leaf_id IN (
            SELECT leaf_id FROM occasion_leaf
            WHERE status IN ('auto_accept', 'human_confirmed')
            GROUP BY leaf_id
            HAVING count(DISTINCT occasion_id)::float / %s > %s
        )
        """, (n_occ, p2config.UBIQUITY_CUTOFF))
    return cur.rowcount
