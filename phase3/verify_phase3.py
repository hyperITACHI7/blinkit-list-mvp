"""Phase 3 — verify the engine.

Each check maps to a numbered edge case. The point is to prove the corrections
FIRE, not that they are written down — a guard nobody has seen trigger is a
guard you do not have.

    python verify_phase3.py
"""

from __future__ import annotations

import sys

import p3config
from budget import parse_budget
from copy_layer import get_copy, name_hash, validate
from db import get_conn, record_check
from engine import assemble, find_gaps, rank_suggestion, resolve_occasion
from engine import ENABLE_OCCASION_EMBEDDING_TIER

PHASE = "phase3"


class R:
    def __init__(self):
        self.rows = []

    def add(self, name, passed, detail):
        self.rows.append((name, passed, detail))
        print(f"  {'ok  ' if passed else 'FAIL'}  {name}: {detail}")
        return passed


def main() -> int:
    print("MVP Phase 3 — engine verification\n")
    from sentence_transformers import SentenceTransformer
    import config as p1config
    emb = SentenceTransformer(p1config.EMBEDDING_MODEL)

    r = R()
    with get_conn() as conn:
        # ---- 3.4 budget parsing -------------------------------------------
        cases = [("birthday party, ₹1500", 1500), ("party under 2k", 2000),
                 ("weekly groceries around Rs 800", 800), ("birthday party", None),
                 ("2 kg atta", None), ("chole under 1.5 lakh", 150_000)]
        bad = [t for t, want in cases if parse_budget(t).rupees != want]
        ok = r.add("3.4 budget parsing", not bad,
                   f"{len(cases) - len(bad)}/{len(cases)} exact"
                   + (f", wrong: {bad}" if bad else "; '2 kg atta' not read as Rs 2"))
        ok &= r.add("3.4 asks, never infers", parse_budget("party budget hmm").ask,
                    "unparseable intent returns ask_budget rather than a guess")

        # ---- 2.4 occasion aliases -----------------------------------------
        m = resolve_occasion(conn, "bday party", emb)
        ok &= r.add("2.4 occasion aliases", m is not None and m.phrase == "birthday party",
                    f"'bday party' -> {m.canonical_name if m else 'None'} "
                    f"[{m.match_kind if m else '-'}]")

        # ---- O8 occasion embedding tier disabled (same evidence as D3) ----
        ok &= r.add("O8 occasion embedding off", not ENABLE_OCCASION_EMBEDDING_TIER,
                    "ENABLE_OCCASION_EMBEDDING_TIER = False")
        wrong_dishes = []
        for q in ("matar paneer", "kadhai paneer", "biryani rice"):
            wm = resolve_occasion(conn, q, emb)
            if wm is not None:
                wrong_dishes.append(f"{q!r}->{wm.canonical_name}")
        ok &= r.add("O8 no wrong-dish substitution", not wrong_dishes,
                    "unmatched phrases return None"
                    if not wrong_dishes else f"still substituting: {wrong_dishes}")

        # ---- happy path ----------------------------------------------------
        a = assemble(conn, "u_weekly", "birthday party, ₹1500", emb, commit=False)
        ok &= r.add("assemble happy path", a.outcome == "ok" and bool(a.items),
                    f"{len(a.items)} items, {sum(1 for i in a.items if i.have)} owned, "
                    f"headroom Rs {(a.headroom_paise or 0)//100}")
        sug = a.suggestion
        ok &= r.add("suggestion emitted", sug is not None,
                    f"{sug.leaf_name} (score {sug.score}, "
                    f"{'same' if sug.same_l1 else 'NEW'} parent)" if sug
                    else f"blocked: {a.suggestion_blocked}")

        # ---- 3.2 the user's own list is excluded ---------------------------
        if sug:
            a2 = assemble(conn, "u_weekly", "birthday party, ₹1500", emb,
                          extra_list=[sug.leaf_id], commit=False)
            same = a2.suggestion and a2.suggestion.leaf_id == sug.leaf_id
            ok &= r.add("3.2 own list excluded", not same,
                        f"after adding {sug.leaf_name} to the list, suggestion "
                        f"moved to {a2.suggestion.leaf_name if a2.suggestion else 'none'}")

        # ---- 3.1 nothing affordable -> no suggestion -----------------------
        # Tested directly on the ranker with zero headroom. Going through a
        # budget string was a bad test: the first attempt used "Rs 20" against
        # a Rs 16 candidate, which is genuinely affordable — the engine was
        # right and the test was wrong.
        occ_b = resolve_occasion(conn, "birthday party", emb)
        gaps_b = find_gaps(conn, occ_b.occasion_id, set())
        s_zero, blk_zero = rank_suggestion(conn, "u_weekly", gaps_b,
                                           set(), set(), headroom_paise=0)
        ok &= r.add("3.1 all-zero score -> absence",
                    s_zero is None and blk_zero == "nothing_affordable",
                    f"{len(gaps_b)} candidates, zero headroom -> "
                    f"suggestion={s_zero}, blocked={blk_zero!r} "
                    f"(absence is a designed output, not an arbitrary row)")

        # and the integration path: a budget genuinely below the cheapest gap
        cheapest = min((g.price_paise for g in gaps_b if g.price_paise), default=None)
        if cheapest and cheapest > 1000:
            a3 = assemble(conn, "u_weekly", "birthday party, Rs 10", emb, commit=False)
            ok &= r.add("3.1 via budget string",
                        a3.suggestion is None,
                        f"cheapest gap is Rs {cheapest // 100}; Rs 10 budget -> "
                        f"blocked={a3.suggestion_blocked!r}")

        # ---- 7.2 / 2.5 / 3.9 deny-list, two-sided --------------------------
        before, = conn.execute("SELECT count(*) FROM abstention_log").fetchone()
        a4 = assemble(conn, "u_sensitive", "birthday party, ₹1500", emb, commit=False)
        a5 = assemble(conn, "u_weekly", "someone unwell", emb, commit=False)
        after, = conn.execute("SELECT count(*) FROM abstention_log").fetchone()
        ok &= r.add("7.2 abstains on sensitive cart",
                    a4.suggestion is None and
                    a4.suggestion_blocked == "sensitive_leaf_in_cart",
                    f"all-sensitive history -> blocked={a4.suggestion_blocked!r}, "
                    f"list still rendered ({len(a4.items)} items)")
        ok &= r.add("2.5 sensitive OCCASION guarded",
                    a5.suggestion is None,
                    f"'someone unwell' -> outcome={a5.outcome!r}, "
                    f"blocked={a5.suggestion_blocked!r}")
        ok &= r.add("7.2 abstention logged silently", after > before,
                    f"{after - before} rows written to abstention_log; "
                    f"nothing surfaced to the user")

        leaked, = conn.execute(
            """
            SELECT count(*) FROM suggestion_log s JOIN leaf l USING (leaf_id)
            WHERE l.sensitive
            """).fetchone()
        ok &= r.add("3.9 sensitive never suggested", leaked == 0,
                    f"{leaked} sensitive leaves ever emitted (must be 0)")

        # ---- 2.3 ubiquitous suppression ------------------------------------
        ub, = conn.execute(
            """
            SELECT count(*) FROM suggestion_log s JOIN leaf l USING (leaf_id)
            WHERE l.ubiquitous
            """).fetchone()
        names = [x[0] for x in conn.execute(
            "SELECT leaf_name FROM leaf WHERE ubiquitous ORDER BY 1").fetchall()]
        ok &= r.add("2.3 staples never suggested", ub == 0,
                    f"{ub} ubiquitous leaves emitted (must be 0); "
                    f"suppressed: {', '.join(names)}")

        # ---- 6.7 unservable occasion ---------------------------------------
        a6 = assemble(conn, "u_weekly", "house party", emb, commit=False)
        ok &= r.add("6.7 unservable fails visibly", a6.outcome == "unserved",
                    f"'house party' -> {a6.outcome!r}: {a6.message!r}")

        # ---- 4.3 unresolvable occasion --------------------------------------
        a7 = assemble(conn, "u_weekly", "deep sea fishing trip", emb, commit=False)
        ok &= r.add("4.3 unresolved is honest", a7.outcome == "unresolved",
                    f"-> {a7.outcome!r}: {a7.message!r}")

        # ---- 3.7 multi-intent ------------------------------------------------
        a8 = assemble(conn, "u_weekly", "birthday party and weekly groceries",
                      emb, commit=False)
        ok &= r.add("3.7 multi-intent declared", bool(a8.notes),
                    a8.notes[0] if a8.notes else "no note emitted")

        # ---- 3.6 nothing left to suggest -------------------------------------
        allleaf = [x[0] for x in conn.execute(
            """
            SELECT leaf_id FROM occasion_leaf ol JOIN occasion o USING (occasion_id)
            WHERE o.phrase = 'rajma' AND ol.status = 'auto_accept'
            """).fetchall()]
        a9 = assemble(conn, "u_empty", "rajma", emb, extra_list=allleaf, commit=False)
        ok &= r.add("3.6 empty state reads as success",
                    a9.suggestion is None and a9.suggestion_blocked == "no_gaps",
                    f"owning every rajma leaf -> {a9.message!r}")

        # ---- 3.10 cold start ---------------------------------------------------
        a10 = assemble(conn, "u_empty", "rajma", emb, commit=False)
        ok &= r.add("3.10 cold start survives",
                    a10.outcome == "ok" and a10.suggestion is not None,
                    f"empty history -> {a10.suggestion.leaf_name if a10.suggestion else 'none'}"
                    f" (every parent novel; ranks on strength)")

        # ---- 6.5 adversarial personas -------------------------------------
        crashed = []
        for (uid,) in conn.execute(
                "SELECT user_id FROM persona WHERE adversarial ORDER BY 1").fetchall():
            for text in ("birthday party, ₹1500", "rajma", "weekly groceries"):
                try:
                    assemble(conn, uid, text, emb, commit=False)
                except Exception as exc:
                    crashed.append(f"{uid}/{text}: {type(exc).__name__}")
        n_adv, = conn.execute(
            "SELECT count(*) FROM persona WHERE adversarial").fetchone()
        ok &= r.add("6.5 adversarial personas", not crashed,
                    f"{n_adv} adversarial personas x 3 inputs, no crashes"
                    if not crashed else f"crashes: {crashed[:3]}")

        # ---- 3.5 copy cache keyed on leaf_name_hash --------------------------
        total, groq_n = conn.execute(
            "SELECT count(*), count(*) FILTER (WHERE source='groq') FROM nudge_copy"
        ).fetchone()
        ok &= r.add("7.5 copy cached offline", total > 0,
                    f"{total} rows ({groq_n} groq / {total - groq_n} template)")

        digits, = conn.execute(
            "SELECT count(*) FROM nudge_copy WHERE copy_text ~ '[0-9]'").fetchone()
        ok &= r.add("7.5 no digits in copy", digits == 0,
                    f"{digits} rows contain a digit (CHECK constraint enforces 0)")

        ok &= r.add("7.5 validator rejects drift",
                    validate("Try our great offer today", "Paper napkins") is None
                    and validate("Most lists include Paper napkins.",
                                 "Paper napkins") is not None,
                    "copy omitting the leaf name is rejected; correct copy passes")

        stale = conn.execute(
            """
            SELECT count(*) FROM nudge_copy c JOIN leaf l USING (leaf_id)
            WHERE c.leaf_name_hash <> substr(encode(sha256(
                  lower(btrim(l.leaf_name))::bytea), 'hex'), 1, 16)
            """).fetchone()[0]
        ok &= r.add("3.5 no stale copy", stale == 0,
                    f"{stale} rows whose leaf was renamed since generation")

        # ---- 3.3 suggestion_log powers the quota AND §9 adjacency ----------
        conn.execute("DELETE FROM suggestion_log WHERE user_id = 'u_quota_probe'")
        conn.execute("INSERT INTO persona (user_id, name) VALUES "
                     "('u_quota_probe','quota probe') ON CONFLICT DO NOTHING")
        conn.execute(
            "INSERT INTO persona_history (user_id, leaf_id) "
            "SELECT 'u_quota_probe', leaf_id FROM persona_history "
            "WHERE user_id = 'u_broad' ON CONFLICT DO NOTHING")
        emitted = []
        for _ in range(p3config.QUOTA_M + 1):
            aq = assemble(conn, "u_quota_probe", "birthday party, ₹5000", emb)
            emitted.append(aq.suggestion.same_l1 if aq.suggestion else None)
        same_run = sum(1 for e in emitted if e is True)
        ok &= r.add("3.3 breadth quota enforced", same_run <= p3config.QUOTA_K,
                    f"{same_run} same-parent suggestions in "
                    f"{p3config.QUOTA_M + 1} emissions "
                    f"(quota k={p3config.QUOTA_K}/m={p3config.QUOTA_M})")

        adj = conn.execute(
            """
            SELECT count(*) FILTER (WHERE NOT same_l1),
                   count(*) FILTER (WHERE same_l1 AND NOT same_l2),
                   count(*) FILTER (WHERE same_l2), count(*)
            FROM suggestion_log
            """).fetchone()
        ok &= r.add("§9 adjacency computable", adj[3] > 0,
                    f"cross-L1={adj[0]}, same-L1={adj[1]}, same-L2={adj[2]} "
                    f"of {adj[3]} (real mechanism, synthetic population)")

        # ---- copy renders for the real suggestion --------------------------
        if sug:
            line = get_copy(conn, sug.leaf_id, sug.leaf_name, sug.reason_code)
            ok &= r.add("copy renders", sug.leaf_name.lower() in line.lower(),
                        f'"{line}"')

        for name, passed, detail in r.rows:
            record_check(conn, PHASE, name, passed, detail)

    passed = sum(1 for _, p, _ in r.rows if p)
    print(f"\n{passed}/{len(r.rows)} checks passed."
          f"{'' if ok else '  ** PHASE 3 NOT COMPLETE **'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
