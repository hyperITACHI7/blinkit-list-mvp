"""Phase 12 — verify the need engine, and verify what it must NEVER do.

Same shape as the earlier suites. Most checks here are DETERMINISTIC: they
exercise retrieval, scoring, parsing and the gate directly, with no Groq call,
so the suite is stable and runs offline. The two checks that do need a model
degrade to a skip rather than a failure — a rate-limited free tier is not a
regression, and a suite that goes red on someone else's quota gets ignored.

The load-bearing checks assert an ABSENCE, as in Phase 11:

  - no universal fallback product can be reached from chat (the ball-pen bug)
  - a concept matching nothing returns NOTHING, never a nearest-anything
  - retrieval never surfaces a sensitive or unservable leaf
  - the inferred-metadata table can be emptied and the app still resolves

    python verify_phase12.py
"""

from __future__ import annotations

import sys

import p12config
import jsonsafe
import needs
import retrieve
import associate as associatelib
from db import get_conn, record_check

PHASE = "phase12"


class R:
    def __init__(self):
        self.rows = []

    def add(self, name, passed, detail):
        self.rows.append((name, bool(passed), detail))
        print(f"  {'ok  ' if passed else 'FAIL'}  {name}: {detail}")
        return bool(passed)


def main() -> int:
    print("MVP Phase 12 — the need engine\n")
    r = R()
    ok = True

    with get_conn() as conn:

        # ---- 1: enrichment exists, and is separated from fact --------------
        n_leaf, = conn.execute(
            "SELECT count(*) FROM leaf WHERE servable").fetchone()
        n_enr, = conn.execute("SELECT count(*) FROM leaf_enrichment").fetchone()
        srcs = {s for (s,) in conn.execute(
            "SELECT DISTINCT source FROM leaf_enrichment").fetchall()}
        cols = {c for (c,) in conn.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = 'leaf_enrichment'").fetchall()}
        # The table must NOT be able to hold a factual claim. This is the
        # schema-level half of §9 and it is checked as a schema fact, not as
        # a promise about what the prompt asks for.
        forbidden = cols & {"compatible_with", "ingredients", "dietary",
                            "material", "specifications", "size"}
        ok &= r.add(
            "every servable leaf has inferred search metadata, and the table "
            "cannot hold a factual claim",
            n_enr >= n_leaf and not forbidden and srcs
            and srcs <= {"LLM_INFERRED", "DERIVED", "MANUAL"},
            f"{n_enr} enrichment rows for {n_leaf} servable leaves, "
            f"sources={sorted(srcs)}, no factual columns")

        # ---- 2: the search document actually carries the new signal --------
        # Before Phase 12 nothing indexed l2 or purpose. If search_doc were
        # only the leaf name this whole phase would be decoration.
        row = conn.execute(
            "SELECT l.leaf_name, e.search_doc FROM leaf_enrichment e "
            "JOIN leaf l USING (leaf_id) WHERE l.leaf_name = 'Car charger'"
        ).fetchone()
        doc = (row[1] if row else "") or ""
        ok &= r.add("search_doc carries purpose and context, not just the name",
                    bool(row) and len(doc) > len(row[0]) * 4
                    and "car" in doc and any(w in doc for w in
                                             ("charg", "battery", "power")),
                    f"{len(doc)} chars for 'Car charger'")

        # ---- 3: exact and synonym still beat inferred tiers -----------------
        hits, _ = retrieve.search_concept(conn, "power bank")
        top = hits[0] if hits else None
        ok &= r.add("an authored taxonomy match outranks every inferred tier",
                    top is not None and top.leaf_name == "Power bank"
                    and top.tier in ("exact", "synonym")
                    and top.score >= 0.95,
                    f"{top.leaf_name} via {top.tier} at {top.score:.2f}"
                    if top else "no hit")

        # ---- 4: the semantic bridge works ----------------------------------
        # The whole point: a phrase that names no product finds A relevant
        # product. Each case accepts several leaves, not one — enrichment is
        # model-written and re-running it can honestly redescribe a product
        # ("device charging" instead of "phone") without becoming wrong, and
        # more than one leaf in this catalogue genuinely answers the phrase
        # ("Phone charger" is as legitimate an answer to "something to keep
        # my phone alive while travelling" as "Power bank" is). Asserting one
        # exact leaf name would be curve-fitting the check to a single
        # enrichment run rather than testing the bridge itself.
        bridges = [
            ("something to keep my phone alive while travelling",
             {"Power bank", "Phone charger", "Car phone mount"}),
            ("cable mess on my desk",
             {"Cable organiser", "USB cable", "HDMI cable"}),
        ]
        bridged = []
        for phrase, acceptable in bridges:
            hits, _ = retrieve.search_concept(conn, phrase)
            bridged.append(any(h.leaf_name in acceptable for h in hits))
        ok &= r.add("a phrase naming no product still reaches a relevant one",
                    all(bridged),
                    f"{sum(bridged)}/{len(bridges)} bridges resolved")

        # ---- 4b: a generic word does not hijack unrelated products ----------
        # Traced during evaluation: "brain food" retrieved Aluminium foil,
        # Chopping board and Serving bowls — none of them food, none relevant
        # to concentration. Root cause: ts_rank_cd has no corpus-wide IDF, so
        # a word that merely appears often in this catalogue's enrichment
        # text ("food") scored at FULL tier confidence, identical to a
        # document matching every word of the concept. Fixed with a
        # domain stopword list for the OR-fallback pass (_OR_STOP).
        hits, _ = retrieve.search_concept(conn, "brain food")
        bad_names = {"Aluminium foil", "Chopping board", "Serving bowls",
                    "Chaat masala"}
        ok &= r.add("a generic shared word does not hijack unrelated "
                    "kitchenware into an unrelated need",
                    not any(h.leaf_name in bad_names for h in hits),
                    f"-> {[h.leaf_name for h in hits]}")

        # Same failure, different generic word: "set" rides along on Cutlery
        # set, Building block set and Fashion earrings' "stud set" alike.
        # "socket set" is the actual concept a live run produced for "power
        # tools" — a category this catalogue does not stock at all — and it
        # must retrieve nothing, not a kitchen item.
        hits, _ = retrieve.search_concept(conn, "socket set")
        ok &= r.add('"set" does not hijack unrelated products either',
                    not hits, f"-> {[h.leaf_name for h in hits]}")

        # ---- 4c: sensitive leaves never reach the taxonomy tier either -------
        # _tier_taxonomy() reuses resolve() verbatim, and resolve() itself does
        # NOT filter sensitive (correct for its normal caller, chat.py's
        # add_items, where the shopper typed the exact name). This module's
        # concepts are all model-proposed, the same relationship
        # live_suggest.py and pivot.py's _catalog_gap_pick have to theirs, and
        # both of those filter sensitive. Traced live: "first aid" (from a
        # trekking plan) exact-synonym-matched Bandages. Checked directly
        # against a leaf name known to be sensitive, bypassing the model.
        sens = conn.execute(
            "SELECT leaf_name FROM leaf WHERE sensitive AND servable LIMIT 1"
        ).fetchone()
        ok &= r.add("the taxonomy tier filters sensitive leaves like every "
                    "other tier does",
                    bool(sens) and not any(
                        h.leaf_id for h in retrieve.search_concept(
                            conn, sens[0])[0]
                        if h.leaf_name == sens[0]),
                    f"probed with {sens[0]!r} (a real sensitive leaf)"
                    if sens else "no sensitive leaf to probe with")

        # ---- 5: NOTHING is returned when nothing matches --------------------
        # §21. The regression this guards is a ranking with no floor, which
        # always returns its top row however bad it is.
        empties = ["xyzzy plugh", "quantum chromodynamics lecture",
                   "industrial lathe"]
        got = {p: retrieve.search_concept(conn, p)[0] for p in empties}
        ok &= r.add("a concept matching nothing returns nothing, not a guess",
                    all(not v for v in got.values()),
                    "; ".join(f"{p!r}->{len(v)}" for p, v in got.items()))

        # ---- 6: sensitive and unservable leaves never surface ---------------
        banned = {i for (i,) in conn.execute(
            "SELECT leaf_id FROM leaf WHERE sensitive OR NOT servable"
        ).fetchall()}
        probes = ["cigarette", "beer", "medicine", "knife", "alcohol",
                  "tobacco", "condom"]
        leaked = []
        for p in probes:
            hits, _ = retrieve.search_concept(conn, p)
            leaked += [h.leaf_name for h in hits if h.leaf_id in banned]
        ok &= r.add("retrieval never surfaces a sensitive or unservable leaf",
                    not leaked,
                    f"{len(banned)} banned leaves, {len(leaked)} leaked")

        # ---- 7: need-group diversity is structural --------------------------
        # Built by hand so the check does not depend on a model call: three
        # groups whose concepts all resolve. If truncation were flat, the
        # first group would take every slot.
        plan = needs.NeedPlan(
            query="synthetic", intent_type="occasion_planning",
            need_groups=[
                needs.NeedGroup("drinks", "essential",
                                ["cola", "soft drink", "juice", "soda"]),
                needs.NeedGroup("snacks", "essential",
                                ["potato chips", "namkeen", "biscuits"]),
                needs.NeedGroup("cleanup", "useful",
                                ["paper napkins", "disposable plates"]),
            ], source="test")
        res = retrieve.retrieve_for_plan(conn, plan)
        l2s = {h.l2 for g in res.groups for h in g.hits}
        dupes = len(res.leaf_ids) != len(set(res.leaf_ids))
        ok &= r.add("retrieval preserves need groups and never repeats a leaf",
                    len(res.groups) >= 3 and len(l2s) >= 3 and not dupes
                    and len(res.leaf_ids) <= p12config.RETRIEVE_TOTAL_CAP,
                    f"{len(res.groups)} groups, {len(res.leaf_ids)} items "
                    f"across {len(l2s)} shelves, no duplicates")

        # ---- 8: priority ordering is imposed by code, not trusted ----------
        shuffled = needs.parse_plan("x", '{"intent_type":"trip",'
                                    '"commerce_relevance":0.9,"need_groups":['
                                    '{"need":"nice to have","priority":"optional",'
                                    '"search_concepts":["chocolate"]},'
                                    '{"need":"must have","priority":"essential",'
                                    '"search_concepts":["water"]}]}')
        ok &= r.add("essentials are reordered to the front regardless of the "
                    "model's ordering",
                    shuffled is not None
                    and [g.priority for g in shuffled.need_groups]
                        == ["essential", "optional"],
                    str([g.priority for g in shuffled.need_groups])
                    if shuffled else "parse failed")

        # ---- 9: tolerant JSON parsing ---------------------------------------
        # The exact failure measured on the first enrichment batch, plus a
        # truncation, plus a fenced response.
        cases = [
            ('{"a": [1, 2],}', {"a": [1, 2]}),
            ('```json\n{"a": 1}\n```', {"a": 1}),
            ('{"rows": [{"n": 1, "generic_type": "x"',
             {"rows": [{"n": 1, "generic_type": "x"}]}),
            ("no json here", None),
            ('[1,2,3]', None),
        ]
        bad = [c for c, want in cases if jsonsafe.loads(c) != want]
        ok &= r.add("model JSON is repaired where safe and refused where not",
                    not bad, f"{len(cases) - len(bad)}/{len(cases)} cases")

        # ---- 10: the off-topic gate refuses to pitch ------------------------
        # Deterministic: the gate is checked directly, no model call.
        low = associatelib.Association(theme="physics", commerce_relevance=0.05,
                                       band="low", concepts=[])
        med_nohits = associatelib.Association(theme="game",
                                              commerce_relevance=0.55,
                                              band="medium",
                                              concepts=["gaming chair"])
        ok &= r.add("no pitch without BOTH relevance and a real catalogue hit",
                    not associatelib.should_pitch(low)
                    and not associatelib.should_pitch(med_nohits)
                    and not associatelib.should_pitch(None),
                    "low band, medium-with-no-hits and None all refuse")

        # ---- 11: THE BALL-PEN CHECK ----------------------------------------
        # The regression this phase exists to prevent, asserted as an absence.
        # chat.py must not be able to reach either blind tier.
        import pivot as pivotlib
        # The probe must name NOTHING the taxonomy knows, or _topic_pick
        # legitimately matches and the two modes agree for the right reason.
        # ("when is the next avengers film out" is not usable here: "avengers"
        # really does match Superhero action figure, which is the behaviour we
        # want to keep.)
        probe = "explain thermodynamics to me please"
        blind = pivotlib.pick_pivot(conn, "u_verify12_blind", probe,
                                    allow_blind=False)
        with_blind = pivotlib.pick_pivot(conn, "u_verify12_blind", probe,
                                         allow_blind=True)
        src = (__import__("pathlib").Path(__file__).resolve().parent.parent
               / "phase6" / "chat.py").read_text(encoding="utf-8")
        no_blind_call = "allow_blind=False" in src and "allow_blind=True" not in src
        ok &= r.add("chat can never reach a blind product fallback",
                    blind is None and with_blind is not None and no_blind_call,
                    "allow_blind=False yields nothing for an unrecognised "
                    "topic; chat.py only ever calls it that way")

        # ---- 12: the app survives losing the inferred metadata --------------
        # Dropping leaf_enrichment must degrade retrieval, not break it. This
        # is what makes the table safe to rebuild in place.
        # ROLLBACK, not copy-and-restore.
        #
        # The first version of this check copied the table aside, deleted it,
        # probed, and re-inserted in a `finally`. The re-insert used SELECT *,
        # which cannot work: `search_tsv` is GENERATED ALWAYS and may not be
        # written. So the restore raised, the `finally` did not complete, and
        # the check destroyed all 264 enrichment rows — a verification suite
        # deleting the data it was verifying.
        #
        # `get_conn()` is autocommit, so an explicit BEGIN/ROLLBACK is needed
        # to get a transaction at all. With one, the delete is never durable
        # no matter what happens in between, and there is no restore path left
        # to get wrong.
        before = len(retrieve.search_concept(conn, "power bank")[0])
        n_before, = conn.execute(
            "SELECT count(*) FROM leaf_enrichment").fetchone()
        conn.execute("BEGIN")
        try:
            conn.execute("DELETE FROM leaf_enrichment")
            still, _ = retrieve.search_concept(conn, "power bank")
            gone, _ = retrieve.search_concept(conn, "cable mess on my desk")
        finally:
            conn.execute("ROLLBACK")
        n_after, = conn.execute(
            "SELECT count(*) FROM leaf_enrichment").fetchone()
        after = len(retrieve.search_concept(conn, "power bank")[0])
        ok &= r.add("an empty enrichment table degrades retrieval instead of "
                    "breaking it",
                    still and still[0].leaf_name == "Power bank"
                    and not gone and after == before
                    and n_after == n_before,
                    f"authored tiers still resolve; semantic bridge goes "
                    f"quiet; restore is lossless ({n_after}/{n_before} rows)")

        # ---- 13: a live plan, if the model is reachable ----------------------
        plan = needs.build_plan("my phone keeps dying in the car",
                                catalogue_hint=retrieve.catalogue_hint(conn))
        if plan.source != "groq":
            r.add("live need plan (skipped — Groq unavailable)", True,
                  f"source={plan.source}, deterministic fallback used")
        else:
            live = retrieve.retrieve_for_plan(conn, plan)
            names = {h.leaf_name for g in live.groups for h in g.hits}
            ok &= r.add("a live plan grounds a real problem in real products",
                        plan.intent_type in ("problem_solving", "product_search")
                        and bool(names & {"Car charger", "Power bank",
                                          "USB cable", "Phone charger"}),
                        f"{plan.intent_type} -> {sorted(names)}")

        for name, passed, detail in r.rows:
            record_check(conn, PHASE, name, passed, detail)

    n_ok = sum(1 for _, p, _ in r.rows if p)
    print(f"\n  {n_ok}/{len(r.rows)} checks passed")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
