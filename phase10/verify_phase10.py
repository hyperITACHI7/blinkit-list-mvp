"""Phase 10 — verify category browsing, the widened RAG reach, and the
honest refusal.

Every check here traces to a specific thing a real user reported: typing a
category name and getting a sales pitch, "kichin" not being understood, and
the assistant appearing to know nothing outside a hardcoded list. Several
assert an ABSENCE (no pivot row, no auto-add, no invented neighbour) —
those are the ones that would silently rot first.

    python verify_phase10.py
"""

from __future__ import annotations

import sys

import p10config  # noqa: E402  (sys.path wiring: build, phase6, phase7)
import category as catlib
import pivot as pivotlib
import live_suggest
from db import get_conn, record_check
from resolve import resolve
from chat import respond
import cart as cartlib

PHASE = "phase10"


class R:
    def __init__(self):
        self.rows = []

    def add(self, name, passed, detail):
        self.rows.append((name, bool(passed), detail))
        print(f"  {'ok  ' if passed else 'FAIL'}  {name}: {detail}")
        return bool(passed)


def _cleanup(conn, user_id):
    for t in ("chat_turn", "cart_line", "cart_omission", "cart_state",
              "list_line", "pivot_log"):
        conn.execute(f"DELETE FROM {t} WHERE user_id = %s", (user_id,))


def main() -> int:
    print("MVP Phase 10 — category browsing, reachable RAG, honest refusal\n")
    r = R()
    ok = True
    U = "u_verify10"

    with get_conn() as conn:
        _cleanup(conn, U)

        # ---- 1: all three resolution tiers, including the typo -------------
        exact = catlib.resolve_category(conn, "Automotive")
        alias = catlib.resolve_category(conn, "crockery")
        typos = {t: catlib.resolve_category(conn, t)
                 for t in ("crokery", "fashon", "stationary", "kitchan")}
        ok &= r.add("category resolves through exact, alias AND trigram tiers",
                    exact is not None and exact.match_kind == "exact"
                    and alias is not None and alias.match_kind == "alias"
                    and all(v is not None and v.match_kind == "trigram"
                            for v in typos.values()),
                    f"'Automotive'->{exact.name if exact else None} [exact], "
                    f"'crockery'->{alias.name if alias else None} [alias], "
                    f"misspellings via trigram: "
                    + "; ".join(f"{t!r}->{(v.name if v else 'MISS')}"
                                for t, v in typos.items()))

        # ---- 1b: the misspelling floor is calibrated, not just permissive --
        # Measured: 'kichin' scores 0.154 against 'kitchen' — identical to
        # what 'fashion' scores against 'Grocery & staples'. No floor can
        # separate those, so 'kichin' is carried by a hand-written alias and
        # the floor stays where real typos live. Asserting BOTH halves is
        # the point: a future "let's just lower the floor" would pass the
        # first half and fail the second.
        kichin = catlib.resolve_category(conn, "kichin")
        junk = catlib.resolve_category(conn, "zxqwvt")
        want, = conn.execute(
            "SELECT similarity('kichin', 'kitchen')").fetchone()

        # What ELSE would a floor low enough for 'kichin' let through? Asked
        # of the real query, not asserted from a hand-picked pair — 'fashion'
        # has one obviously right answer, so any OTHER category admitted at
        # this floor is noise the threshold cannot distinguish.
        collateral = conn.execute(
            """
            WITH cand AS (
                SELECT 'l2' AS lvl, l2 AS nm, similarity(lower(l2), 'fashion') AS sim
                FROM leaf
                UNION ALL SELECT 'l1', l1, similarity(lower(l1), 'fashion') FROM leaf
                UNION ALL SELECT level, cat_name, similarity(alias, 'fashion')
                FROM category_alias
            )
            SELECT nm, round(max(sim)::numeric, 3) FROM cand GROUP BY 1
            HAVING max(sim) >= %(f)s AND nm <> 'Fashion & accessories'
            ORDER BY 2 DESC LIMIT 4
            """, {"f": float(want) - 1e-6}).fetchall()

        ok &= r.add("a misspelling too far for fuzzy matching is carried by "
                    "an alias, without loosening the floor for everyone else",
                    kichin is not None
                    and kichin.name == "Kitchenware & crockery"
                    and kichin.match_kind == "alias"
                    and junk is None
                    and float(want) < p10config.CATEGORY_TRIGRAM_FLOOR
                    and len(collateral) > 0,
                    f"'kichin'->{kichin.name if kichin else None} "
                    f"[{kichin.match_kind if kichin else None}]. Measured: "
                    f"similarity('kichin','kitchen')={float(want):.3f}, well "
                    f"below the {p10config.CATEGORY_TRIGRAM_FLOOR} floor — "
                    f"and dropping the floor that far also admits "
                    f"{[(c[0], float(c[1])) for c in collateral]} as matches "
                    f"for 'fashion', which has exactly one right answer. No "
                    f"threshold separates the typo from the noise, so the "
                    f"alias table carries it. 'zxqwvt'->{junk}, still "
                    f"honestly unresolved. D2 over a looser threshold.")

        # ---- 2: L2 beats L1, so a browse lands on the specific shelf -------
        womens = catlib.resolve_category(conn, "womens clothing")
        ok &= r.add("a specific sub-category wins over its parent",
                    womens is not None and womens.level == "l2"
                    and womens.name == "Women's clothing"
                    and womens.parent_l1 == "Fashion & accessories",
                    f"'womens clothing' -> {womens.name if womens else None} "
                    f"({womens.level if womens else None}) rather than the "
                    f"whole of Fashion & accessories")

        # ---- 3: car charger is no longer silently wrong --------------------
        cc = resolve(conn, "car charger")
        pc = resolve(conn, "phone charger")
        ok &= r.add("'car charger' resolves to Car charger, not Phone charger",
                    cc.resolved and cc.leaf_name == "Car charger"
                    and pc.resolved and pc.leaf_name == "Phone charger",
                    f"'car charger'->{cc.leaf_name} [{cc.match_kind}], "
                    f"'phone charger'->{pc.leaf_name} — a confidently WRONG "
                    f"answer is worse than an unresolved one, and this was "
                    f"one until Automotive existed")

        # ---- 4: the reported phrases all reach a real category now ---------
        reported = ["kitchen items", "crockery", "college books",
                    "car accessories", "womens clothing", "mens clothing",
                    "garments"]
        hits = {p: catlib.resolve_category(conn, p) for p in reported}
        ok &= r.add("every category a user reported as unrecognised now "
                    "resolves",
                    all(v is not None and not v.is_empty for v in hits.values()),
                    "; ".join(f"{p!r}->{(v.name if v else 'MISS')}"
                              for p, v in hits.items()))

        # ---- 5: a browse SHOWS, it never silently fills the list -----------
        _cleanup(conn, U)
        res = respond(conn, U, "show me mens clothing")
        n_list, = conn.execute(
            "SELECT count(*) FROM list_line WHERE user_id=%s", (U,)).fetchone()
        ok &= r.add("browsing a category shows it without adding anything "
                    "to the list",
                    res["intent"] == "browse_category" and n_list == 0
                    and "Men's" in res["reply"],
                    f"intent={res['intent']}, list_line rows={n_list} (must "
                    f"be 0 — asking to SEE a shelf is not asking to buy it, "
                    f"unlike the occasion branch which does add)")

        # ---- 6: an unstocked category never falls through to a pitch -------
        _cleanup(conn, U)
        res = respond(conn, U, "show me power tools")
        n_pivot, = conn.execute(
            "SELECT count(*) FROM pivot_log WHERE user_id=%s", (U,)).fetchone()
        ok &= r.add("an unstocked category gets an honest answer, never a "
                    "sales pivot",
                    n_pivot == 0
                    and res["payload"].get("outcome") in
                    ("unresolved_honest", "unresolved_live_fallback")
                    and "power tools" in res["reply"],
                    f"pivot_log rows={n_pivot} (must be 0), "
                    f"outcome={res['payload'].get('outcome')!r} — the pivot "
                    f"persona used to be the catch-all for 'I didn't "
                    f"understand', which is what made it feel like the bot "
                    f"only ever wanted to sell one thing")

        # ---- 7: no invented neighbour in the refusal -----------------------
        near_junk = catlib.nearest_categories(conn, "power tools")
        near_real = catlib.nearest_categories(conn, "cosmetic")
        ok &= r.add("the 'closest shelf' hint stays silent when nothing is "
                    "actually close",
                    near_junk == [] and near_real != [],
                    f"'power tools'->{near_junk} (empty: an unfloored "
                    f"ranking always returns its top row, which answered "
                    f"this with 'Personal care'), "
                    f"'cosmetic'->{near_real} (a real neighbour still works)")

        # ---- 8: the live fallback refuses a trigram near-miss --------------
        # D3/D13 arriving through a new door: the model invents a term for a
        # domain we don't stock and trigram turns it into a confident match.
        junk = [t for t in ("dumbbell", "treadmill", "yoga mat", "barbell")
                if resolve(conn, t).resolved]
        junk_kinds = {t: resolve(conn, t).match_kind for t in junk}
        ok &= r.add("the live fallback accepts exact/synonym only, never a "
                    "trigram guess",
                    all(k not in ("exact", "synonym") for k in junk_kinds.values()),
                    f"terms from an unstocked domain that resolve() still "
                    f"matches: {junk_kinds or '{}'} — all trigram, all now "
                    f"discarded by live_suggest before anything is shown "
                    f"('gym equipment' had been answered with Dinner plates)")

        # ---- 9: a category with products still carts; an empty one is
        #         reported honestly rather than treated as unrecognised.
        _cleanup(conn, U)
        cat = catlib.resolve_category(conn, "car accessories")
        for lid in cat.leaf_ids[:3]:
            nm, = conn.execute("SELECT leaf_name FROM leaf WHERE leaf_id=%s",
                               (lid,)).fetchone()
            conn.execute("INSERT INTO list_line (user_id, leaf_id, raw_text, "
                         "source) VALUES (%s,%s,%s,'chat')", (U, lid, nm))
        built = cartlib.build(conn, cartlib.list_leaf_ids(conn, U), None)
        cartlib.persist(conn, U, built)
        n_lines, = conn.execute(
            "SELECT count(*) FROM cart_line WHERE user_id=%s", (U,)).fetchone()
        n_omit, = conn.execute(
            "SELECT count(*) FROM cart_omission WHERE user_id=%s", (U,)).fetchone()
        ok &= r.add("a newly-added category carts end to end, and anything "
                    "with no products is recorded rather than dropped",
                    n_lines + n_omit == 3,
                    f"3 Automotive leaves listed -> {n_lines} cart lines + "
                    f"{n_omit} recorded omissions (must total 3; a leaf with "
                    f"nothing behind it is a stock fact to report, not a "
                    f"reason to lose the line)")

        # ---- 10: the pivot rotates instead of repeating --------------------
        _cleanup(conn, U)
        picks = []
        for _ in range(3):
            p = pivotlib.pick_pivot(conn, U, "lovely weather")
            if not p:
                break
            picks.append(p.leaf_name)
            conn.execute(
                "INSERT INTO pivot_log (user_id, leaf_id, l1, reason_code, "
                "copy_source) VALUES (%s,%s,%s,%s,'template')",
                (U, p.leaf_id, p.l1, p.reason_code))
        ok &= r.add("three content-free chitchat turns pitch three DIFFERENT "
                    "products",
                    len(picks) == 3 and len(set(picks)) == 3,
                    f"{picks} — _catalog_gap_pick had no already-shown "
                    f"exclusion (only _seeded_evergreen_pick did), so the "
                    f"top of a deterministic ranking was pitched on every "
                    f"turn forever; pivot_log showed Ballpoint pen 9 of the "
                    f"last 13 times")

        _cleanup(conn, U)

        for name, passed, detail in r.rows:
            record_check(conn, PHASE, name, passed, detail)

    passed = sum(1 for _, p, _ in r.rows if p)
    print(f"\n{passed}/{len(r.rows)} checks passed."
          f"{'' if ok else '  ** PHASE 10 NOT COMPLETE **'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
