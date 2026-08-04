"""Phase 6 — the cart builder. Zero model involvement.

Turns a list of LEAVES (categories) into a cart of concrete PRODUCTS, picking
the highest-rated product per leaf and fitting the total to a budget.

WHY NO MODEL TOUCHES THIS
-------------------------
Design Goal 3 is "deterministic decides, model assists". Choosing what a
shopper buys and what it costs is the decision, so it is arithmetic here and
nowhere near the chat layer. The model can misread "add rice"; it can never
pick a product, invent a price, or silently drop something from the cart.

THE CHOICE RULE
---------------
    rating DESC, price ASC, product_id ASC

Fully ordered, so the same list always builds the same cart. The last key is
what makes it total — without it two products with equal rating and price
would swap places between runs and the cart would be unreproducible, which is
the same defect 4.2's seed exists to prevent.

FITTING THE BUDGET — two stages, in this order
----------------------------------------------
    1. DOWNGRADE   swap the costliest line for a cheaper product in the SAME
                   leaf (best-rated among the affordable ones). The shopper
                   still gets every category they asked for.
    2. DROP        only once no downgrade can help. Most expensive first, so
                   the largest number of items survives.

Downgrading before dropping matters: a cart missing an item the shopper asked
for is a worse failure than a cart with a cheaper brand of it.

Nothing is ever removed silently. Every drop is written to `cart_omission` and
surfaced by the chat layer, because an item that vanishes without a word is
the one outcome a shopper cannot recover from.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import p6config


@dataclass
class CartLine:
    leaf_id: int
    leaf_name: str
    l1: str
    product_id: int
    product_name: str
    brand: str | None
    quantity: str | None
    price_paise: int
    rating: float
    rating_count: int
    provenance: str
    price_provenance: str
    reason: str          # top_rated | downgraded_for_budget | user_picked
    qty: int = 1


@dataclass
class Cart:
    lines: list[CartLine] = field(default_factory=list)
    omitted: list[dict] = field(default_factory=list)
    budget_paise: int | None = None

    @property
    def total_paise(self) -> int:
        return sum(l.price_paise * l.qty for l in self.lines)

    @property
    def downgrades(self) -> int:
        return sum(1 for l in self.lines if l.reason == "downgraded_for_budget")

    @property
    def within_budget(self) -> bool:
        return self.budget_paise is None or self.total_paise <= self.budget_paise


def _products_for(conn, leaf_ids: list[int]) -> dict[int, list[dict]]:
    """Every priced product for these leaves, best first."""
    if not leaf_ids:
        return {}
    rows = conn.execute(
        """
        SELECT p.leaf_id, l.leaf_name, l.l1, p.product_id, p.name, p.brand,
               p.quantity, p.price_paise, p.rating, p.rating_count,
               p.provenance, p.price_provenance
        FROM product p JOIN leaf l USING (leaf_id)
        WHERE p.leaf_id = ANY(%s) AND p.price_paise IS NOT NULL
        ORDER BY p.leaf_id, p.rating DESC, p.price_paise ASC, p.product_id ASC
        """, (leaf_ids,)).fetchall()
    out: dict[int, list[dict]] = {}
    for r in rows:
        out.setdefault(r[0], []).append({
            "leaf_id": r[0], "leaf_name": r[1], "l1": r[2], "product_id": r[3],
            "product_name": r[4], "brand": r[5], "quantity": r[6],
            "price_paise": r[7], "rating": float(r[8]) if r[8] is not None else 0.0,
            "rating_count": r[9] or 0, "provenance": r[10],
            "price_provenance": r[11],
        })
    return out


def build(conn, leaf_ids: list[int], budget_paise: int | None = None,
         quantities: dict[int, int] | None = None) -> Cart:
    """Pick one product per leaf and fit the total to the budget.

    `quantities` (leaf_id -> qty) seeds each line's starting quantity —
    e.g. the list-level stepper (`list_line.quantity`, summed across any
    duplicate lines for the same leaf by `list_quantities()`). Missing a
    leaf_id defaults to 1, same as before this existed.
    """
    quantities = quantities or {}
    # Preserve the caller's order but drop duplicates — a shopper who wrote
    # "milk" twice wants one carton, not two (their combined quantity
    # still lands on the single resulting line via `quantities`).
    seen, ordered = set(), []
    for lid in leaf_ids:
        if lid not in seen:
            seen.add(lid)
            ordered.append(lid)

    catalogue = _products_for(conn, ordered)
    cart = Cart(budget_paise=budget_paise)

    for lid in ordered:
        options = catalogue.get(lid) or []
        if not options:
            cart.omitted.append({"leaf_id": lid, "reason": "no_products"})
            continue
        best = options[0]
        cart.lines.append(CartLine(**best, reason="top_rated",
                                   qty=max(1, quantities.get(lid, 1))))

    if budget_paise is None:
        return cart

    # --- stage 1: downgrade ------------------------------------------------
    # Repeatedly take the most expensive line and move it to the best-rated
    # cheaper option in its own leaf. Terminates because each pass strictly
    # lowers that line's price or marks it unimprovable.
    exhausted: set[int] = set()
    while cart.total_paise > budget_paise:
        candidates = [l for l in cart.lines if l.leaf_id not in exhausted]
        if not candidates:
            break
        line = max(candidates, key=lambda l: (l.price_paise, l.leaf_id))
        cheaper = [o for o in catalogue[line.leaf_id]
                   if o["price_paise"] < line.price_paise]
        if not cheaper:
            exhausted.add(line.leaf_id)
            continue
        # Best rating among cheaper options; same total ordering as above.
        pick = max(cheaper, key=lambda o: (o["rating"], -o["price_paise"],
                                           -o["product_id"]))
        idx = cart.lines.index(line)
        # qty carries over explicitly — CartLine's dataclass default (1)
        # would otherwise silently reset a multi-quantity line back to one
        # unit the moment it gets downgraded to fit the budget.
        cart.lines[idx] = CartLine(**pick, reason="downgraded_for_budget",
                                   qty=line.qty)

    # --- stage 2: drop ------------------------------------------------------
    while cart.total_paise > budget_paise and cart.lines:
        line = max(cart.lines, key=lambda l: (l.price_paise, l.leaf_id))
        cart.lines.remove(line)
        cart.omitted.append({"leaf_id": line.leaf_id, "reason": "over_budget",
                             "leaf_name": line.leaf_name})

    return cart


def persist(conn, user_id: str, cart: Cart) -> None:
    """Write the auto-built cart, leaving hand-picked lines untouched.

    The `reason <> 'user_picked'` clause is load-bearing. Without it every
    rebuild would delete the products the shopper chose themselves — and since
    picking an item also removes it from the list, the rebuild would not put
    them back. The choices would simply vanish.
    """
    conn.execute("DELETE FROM cart_line WHERE user_id = %s "
                 "AND reason <> 'user_picked'", (user_id,))
    conn.execute("DELETE FROM cart_omission WHERE user_id = %s", (user_id,))
    for l in cart.lines:
        conn.execute(
            "INSERT INTO cart_line (user_id, leaf_id, product_id, price_paise, "
            "qty, rating, reason) VALUES (%s,%s,%s,%s,%s,%s,%s) "
            "ON CONFLICT (user_id, leaf_id) DO UPDATE SET "
            "product_id = EXCLUDED.product_id, price_paise = EXCLUDED.price_paise, "
            "qty = EXCLUDED.qty, rating = EXCLUDED.rating, "
            "reason = EXCLUDED.reason",
            (user_id, l.leaf_id, l.product_id, l.price_paise, l.qty, l.rating,
             l.reason))
    # This loop used to sit dead below an early `return` in a different
    # function (referencing a `cart` name that didn't even exist there),
    # so `cart_omission` was NEVER actually written — only the in-memory
    # `Cart.omitted` list was ever correct, meaning any page reload showed
    # zero omissions even right after a real drop. Fixed by moving it to
    # where persist() already deletes the stale rows, two lines up.
    for o in cart.omitted:
        conn.execute(
            "INSERT INTO cart_omission (user_id, leaf_id, reason) "
            "VALUES (%s,%s,%s) ON CONFLICT (user_id, leaf_id) "
            "DO UPDATE SET reason = EXCLUDED.reason",
            (user_id, o["leaf_id"], o["reason"]))


def picked_total_paise(conn, user_id: str) -> int:
    """What the shopper has already committed by hand."""
    row = conn.execute(
        "SELECT COALESCE(sum(price_paise * qty), 0) FROM cart_line "
        "WHERE user_id = %s AND reason = 'user_picked'", (user_id,)).fetchone()
    return int(row[0])


def list_leaf_ids(conn, user_id: str) -> list[int]:
    """Categories the auto-builder should still choose a product for.

    Excludes any category the shopper has already chosen by hand (picking a
    product TICKS its list line rather than removing it, so without this the
    builder would see the category still on the list, pick its own product,
    and overwrite the hand-picked row through `UNIQUE (user_id, leaf_id)` —
    quietly undoing the choice that `persist()` goes out of its way to
    protect), AND excludes any line the shopper ticked by hand to mean
    "I already have this / it's covered offline" — a checked line is a
    stated reason not to spend cart budget on it, not decoration.
    """
    return [r[0] for r in conn.execute(
        """
        SELECT ll.leaf_id FROM list_line ll
        WHERE ll.user_id = %s AND ll.leaf_id IS NOT NULL AND NOT ll.ticked
          AND NOT EXISTS (SELECT 1 FROM cart_line cl
                          WHERE cl.user_id = ll.user_id
                            AND cl.leaf_id = ll.leaf_id
                            AND cl.reason = 'user_picked')
        ORDER BY ll.line_id
        """, (user_id,)).fetchall()]


def list_quantities(conn, user_id: str) -> dict[int, int]:
    """leaf_id -> total quantity across every non-excluded list line.

    Summed rather than last-one-wins: two list lines for the same leaf
    (typed twice, or added by both chat and occasion) should combine into
    one cart line for the combined amount, not silently pick one.
    """
    rows = conn.execute(
        """
        SELECT ll.leaf_id, sum(ll.quantity) FROM list_line ll
        WHERE ll.user_id = %s AND ll.leaf_id IS NOT NULL AND NOT ll.ticked
          AND NOT EXISTS (SELECT 1 FROM cart_line cl
                          WHERE cl.user_id = ll.user_id
                            AND cl.leaf_id = ll.leaf_id
                            AND cl.reason = 'user_picked')
        GROUP BY ll.leaf_id
        """, (user_id,)).fetchall()
    return {r[0]: int(r[1]) for r in rows}


def rebuild_if_exists(conn, user_id: str) -> bool:
    """Re-run the build after the list changed. No-op if no cart was built.

    A cart is a VIEW OF THE LIST, not a separate document. Left alone it drifts:
    removing an item used to leave it sitting in the cart, so the assistant
    said "Removed Paneer" while Paneer was still on screen with a price. Any
    mutation of the list therefore rebuilds on the same budget.

    A Phase 9 payment claim is the same problem one layer up: it must not
    outlive the cart it was for, so any list mutation clears it here, at the
    single choke point every list mutation already flows through — a cheap
    no-op delete when nothing was paid.
    """
    conn.execute("DELETE FROM order_payment WHERE user_id = %s", (user_id,))
    row = conn.execute(
        "SELECT budget_paise FROM cart_state WHERE user_id = %s",
        (user_id,)).fetchone()
    if row is None:
        return False
    leaf_ids = list_leaf_ids(conn, user_id)
    if not leaf_ids:
        conn.execute("DELETE FROM cart_line WHERE user_id = %s "
                     "AND reason <> 'user_picked'", (user_id,))
        conn.execute("DELETE FROM cart_omission WHERE user_id = %s", (user_id,))
        conn.execute("DELETE FROM cart_state WHERE user_id = %s", (user_id,))
        return True

    # Money already committed by hand is spent. The auto-builder gets what is
    # left, so a shopper who picked an expensive item themselves sees the rest
    # of the cart tighten rather than the budget quietly double.
    budget = row[0]
    if budget is not None:
        budget = max(0, budget - picked_total_paise(conn, user_id))
    persist(conn, user_id,
           build(conn, leaf_ids, budget, list_quantities(conn, user_id)))
    return True


def remember_budget(conn, user_id: str, budget_paise: int | None) -> None:
    conn.execute(
        "INSERT INTO cart_state (user_id, budget_paise) VALUES (%s, %s) "
        "ON CONFLICT (user_id) DO UPDATE SET budget_paise = EXCLUDED.budget_paise, "
        "built_at = now()", (user_id, budget_paise))


def to_json(cart: Cart) -> dict:
    return {
        "lines": [{
            "leaf_id": l.leaf_id, "leaf_name": l.leaf_name, "l1": l.l1,
            "product_id": l.product_id, "product_name": l.product_name,
            "brand": l.brand, "quantity": l.quantity, "qty": l.qty,
            "price": round(l.price_paise / 100),
            "line_total": round(l.price_paise * l.qty / 100),
            "rating": l.rating, "rating_count": l.rating_count,
            "provenance": l.provenance,
            "price_provenance": l.price_provenance,
            # Never rendered without this: the rating is invented.
            "rating_provenance": "SYNTHETIC",
            "reason": l.reason,
        } for l in cart.lines],
        "omitted": cart.omitted,
        "total": round(cart.total_paise / 100),
        "budget": round(cart.budget_paise / 100) if cart.budget_paise else None,
        "within_budget": cart.within_budget,
        "downgrades": cart.downgrades,
    }
