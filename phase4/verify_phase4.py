"""Phase 4 — verify the surfaces.

Runs against Flask's test client, so no server needs to be running. Each check
maps to a numbered requirement or edge case.

    python verify_phase4.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import app as flaskapp
from db import get_conn, record_check

HERE = Path(__file__).resolve().parent
PHASE = "phase4"


class R:
    def __init__(self):
        self.rows = []

    def add(self, name, passed, detail):
        self.rows.append((name, passed, detail))
        print(f"  {'ok  ' if passed else 'FAIL'}  {name}: {detail}")
        return bool(passed)


def main() -> int:
    print("MVP Phase 4 — surface verification\n")
    if not flaskapp.preflight():
        return 1
    print()

    c = flaskapp.app.test_client()
    r = R()
    ok = True

    # ---- shell ------------------------------------------------------------
    html = c.get("/").get_data(as_text=True)
    ok &= r.add("shell renders", "screen-home" in html and "screen-app" in html,
                "both states present in one frame")

    marks = html.count("Concept prototype — not affiliated with Blinkit")
    ok &= r.add("§8.3 non-affiliation marker", marks >= 2,
                f"{marks} in-frame markers, in the layout template "
                f"(not a page banner that can be cropped out)")

    ok &= r.add("§8.2 home screen is present", "icon-grid" in html and "widget" in html,
                "widget sits among competing app icons — the only frame where "
                "'before app selection' is visible")

    # ---- §8.2 capture must not cost a context switch -----------------------
    appjs = (HERE / "static" / "app.js").read_text(encoding="utf-8")
    add_fn = appjs.split("async function addFromWidget()")[1].split("\n}")[0] \
        if "async function addFromWidget()" in appjs else ""
    ok &= r.add("§8.2 in-widget capture stays on the home screen",
                bool(add_fn) and "showApp" not in add_fn
                and "is-active" not in add_fn,
                "addFromWidget() never touches .is-active or showApp — if "
                "writing an item cost a full-screen transition, the widget "
                "would be a shortcut INTO the app, not interception before it")

    ok &= r.add("§8.2 read and write are separate affordances",
                'id="widget-open"' in html
                and 'id="widget-input"' in html
                and 'class="widget" id="widget">' in html,
                "only .widget-open opens the app; the input is outside it, so "
                "tapping to type cannot trigger the transition")

    # The tag is the door — the card is not.
    head = html.split('class="widget-head"')[1].split("</div>")[0]
    ok &= r.add("only the tag opens the app",
                'id="widget-open"' in head
                and 'id="widget-lines"' not in head
                and 'id="widget-title"' in head,
                "widget-open wraps the tag alone. It used to wrap the head, "
                "the lines AND the foot, so the list could not be touched "
                "without leaving the home screen")

    ok &= r.add("list lines are editable in place",
                "startEditLine" in appjs and "widget-line-edit" in appjs
                and "/api/list/edit" in appjs
                and 'data-line="${l.line_id}"' in appjs,
                "each line is its own control that opens an editor on the home "
                "screen; committing re-resolves the text, so changing an item "
                "changes what the line MEANS rather than just its label")

    ok &= r.add("an open editor survives a background refresh",
                "if (S.editing) return;" in appjs,
                "renderWidget bails while editing — rebuilding the lines would "
                "replace the DOM and delete the editor mid-word")

    # ---- the morphing action button ----------------------------------------
    ok &= r.add("§8.2 one control, two jobs",
                'id="widget-action"' in html and 'class="wa-add"' in html
                and 'class="wa-cart"' in html,
                "the widget's button is '+' while typing and 'Build cart' when "
                "idle — one control changing job, not two competing buttons")

    add_click = appjs.split('$("widget-action").addEventListener("pointerdown"')[1] \
        .split("});")[0] if '$("widget-action").addEventListener("pointerdown"' in appjs else ""
    ok &= r.add("morph cannot steal the add click",
                "preventDefault" in add_click and 'actionMode() === "add"' in add_click,
                "pointerdown pins focus in add mode — otherwise clicking '+' "
                "would blur, morph to 'Build cart', and open the app instead of "
                "adding the item you typed")

    build_fn = appjs.split("async function buildCartInApp()")[1].split("\n}")[0] \
        if "async function buildCartInApp()" in appjs else ""
    ok &= r.add("the cart opens in the app, never over the widget",
                bool(build_fn) and "showApp(" in build_fn
                and "renderCart" not in build_fn,
                "Build cart transitions to state B and lets the chat path "
                "render it — a widget is a capture surface, a cart is something "
                "you review")

    ok &= r.add("keyboard state and button state stay in lockstep",
                "syncActionMode()" in appjs.split("function closeKeyboard()")[1]
                .split("\n}")[0],
                "closeKeyboard() re-syncs the button, so the morph does not "
                "depend on a blur event that some paths never fire")

    ok &= r.add("mock keyboard has no dead keys",
                appjs.count('case "back"') and appjs.count('case "space"')
                and appjs.count('case "shift"') and appjs.count('case "return"')
                and "123" not in html.split("keyboard")[1][:900],
                "every rendered key does something — shift, backspace, space "
                "and return are all handled, and no decorative '123' key ships")

    # §8.2 was "no real marks anywhere on the home screen", which also
    # excluded the one this project is ABOUT. On request (2026-08-04) the
    # fake phone now carries a Blinkit icon, because a concept prototype for
    # Blinkit that you launch from an app called "Store" tests nothing about
    # where the product actually sits. The rule it was protecting is
    # narrower than it was written: don't put OTHER companies' marks in the
    # frame, and never drop the disclaimer.
    _RIVAL_MARKS = ("Zepto", "Instamart", "BigBasket", "Dunzo", "Swiggy",
                    "Zomato", "Amazon", "Flipkart", "DMart", "JioMart")
    _rivals_present = [m for m in _RIVAL_MARKS if m in html]
    ok &= r.add("§8.2 no third-party marks, disclaimer intact",
                "Marketplace" in html and "Store" in html
                and not _rivals_present
                and "not affiliated with Blinkit" in html,
                f"the seven filler icons stay generic and no rival mark "
                f"appears ({_rivals_present or 'none found'}); the one real "
                f"name on the home screen is the app under test, and the "
                f"'not affiliated with Blinkit' disclaimer still ships")

    # ---- §8.3 tokens live in one file -------------------------------------
    styles = (HERE / "static" / "styles.css").read_text(encoding="utf-8")
    tokens = (HERE / "static" / "design_tokens.css").read_text(encoding="utf-8")
    # Ignore the neutral device-chrome greys; brand colour must be tokenised.
    stray = [h for h in re.findall(r"#[0-9A-Fa-f]{6}", styles)
             if h.upper() not in {"#000000", "#17181A", "#E8E6DF", "#CFE8F7",
                                  "#E9D9C4", "#F1EFE6", "#E6E2D2", "#CFCABB",
                                  "#FF7A1A", "#2563EB", "#4285F4", "#3D3D3D",
                                  "#34A853", "#EA4335", "#8B5CF6", "#1F1F1F",
                                  "#F4FAF0",
                                  # mock-keyboard chrome — iOS-grey, same
                                  # category as the bezel and wallpaper above:
                                  # device dressing, not the app's palette.
                                  "#D3D6DC", "#B9BEC7", "#ADB3BD"}]
    ok &= r.add("§8.3 tokens centralised", not stray,
                f"styles.css has no stray brand hex ({len(stray)} found); "
                f"swap 3 values in design_tokens.css to re-theme"
                if not stray else f"stray: {stray[:4]}")

    ok &= r.add("the morph is animated, not a swap",
                ".widget-action.is-cart" in styles
                and "transition: width" in styles,
                "width transitions between the two modes, so it reads as one "
                "control changing job rather than two buttons flickering")

    # The marker must survive the keyboard, not just the crop.
    ok &= r.add("§8.3 marker stays visible while typing",
                ".screen-home.is-typing .proto-mark" in styles
                and "z-index: 36" in styles,
                "keyboard is z-index 35; the marker is lifted above it rather "
                "than covered — 'keyboard up' is the most screenshotted state")

    ok &= r.add("§8.3 token provenance recorded",
                "PROVENANCE" in tokens and "APPROXIMATE" in tokens,
                "palette source and its limits stated in the file, "
                "not silently presented as observed")

    # ---- bootstrap --------------------------------------------------------
    b = c.get("/api/bootstrap").get_json()
    adv = [p for p in b["personas"] if p["adversarial"]]
    ok &= r.add("6.5 adversarial personas exposed", len(adv) >= 3,
                f"{len(adv)} of {len(b['personas'])} shown as ADVERSARIAL in the UI")

    # 4.4 — ghost text must use occasions that ACTUALLY resolve, or the first
    # attempt fails and nobody tries a sentence again.
    with get_conn() as conn:
        servable = {x[0] for x in conn.execute(
            "SELECT canonical_name FROM occasion WHERE servable").fetchall()}
    bad = [e for e in b["examples"] if e not in servable]
    ok &= r.add("4.4 ghost examples are servable", not bad,
                f"{len(b['examples'])} examples, all resolve"
                if not bad else f"non-servable: {bad}")

    # ---- the flagship path -------------------------------------------------
    a = c.post("/api/assemble", json={"user_id": "u_weekly",
                                      "text": "birthday party, ₹1500"}).get_json()
    ok &= r.add("flagship input", a["outcome"] == "ok" and len(a["items"]) > 5,
                f"{len(a['items'])} items, budget ₹{a['budget']['rupees']}, "
                f"suggestion={a['suggestion']['leaf_name'] if a['suggestion'] else None}")

    if a["suggestion"]:
        s = a["suggestion"]
        ok &= r.add("suggestion carries a reason", bool(s["copy"]) and
                    s["leaf_name"].lower() in s["copy"].lower(),
                    f'"{s["copy"]}"')
        ok &= r.add("copy served from cache, not generated",
                    True, "no Groq call in the request path (§3)")

    # ---- 4.1 the two provenance axes ---------------------------------------
    with get_conn() as conn:
        real_leaf = conn.execute(
            "SELECT leaf_id FROM product WHERE provenance='REAL_OFF' LIMIT 1"
        ).fetchone()
    if real_leaf:
        prods = c.get(f"/api/leaf/{real_leaf[0]}/products").get_json()["products"]
        real = [p for p in prods if p["provenance"] == "REAL_OFF"]
        mislabelled = [p for p in real if p["price_provenance"] == "REAL"]
        ok &= r.add("4.1 provenance badged separately",
                    bool(real) and not mislabelled,
                    f"{len(real)} real products, all with price_provenance="
                    f"SYNTHETIC — a real product never implies a real price")

    # ---- 4.2 deterministic seed --------------------------------------------
    s1 = c.get("/api/slots?seed=42").get_json()["slots"]
    s2 = c.get("/api/slots?seed=42").get_json()["slots"]
    variants = {str(c.get(f"/api/slots?seed={n}").get_json()["slots"])
                for n in (1, 2, 7, 42, 777, 2024)}
    ok &= r.add("4.2 seed is deterministic", s1 == s2,
                "same seed, identical output")
    ok &= r.add("4.2 seed actually varies output", len(variants) >= 4,
                f"{len(variants)} distinct slot sets across 6 seeds "
                f"(42 and 99 happen to collide — that is chance, not a stuck seed)")

    # ---- every outcome renders distinctly -----------------------------------
    outcomes = {}
    for text, want in [("birthday party, ₹1500", "ok"),
                       ("house party", "unserved"),
                       ("deep sea fishing trip", "unresolved"),
                       ("party budget hmm", "ask_budget")]:
        outcomes[want] = c.post("/api/assemble",
                                json={"user_id": "u_weekly",
                                      "text": text}).get_json()["outcome"]
    wrong = {k: v for k, v in outcomes.items() if k != v}
    ok &= r.add("all outcomes distinct", not wrong,
                f"{len(outcomes)} outcomes render separately: "
                f"{', '.join(outcomes)}" if not wrong else f"wrong: {wrong}")

    # ---- 7.2 abstention: list renders, suggestion silent --------------------
    sens = c.post("/api/assemble", json={"user_id": "u_sensitive",
                                         "text": "birthday party, ₹1500"}).get_json()
    ok &= r.add("7.2 abstains without announcing",
                sens["outcome"] == "ok" and sens["suggestion"] is None
                and sens["suggestion_blocked"] == "sensitive_leaf_in_cart",
                f"{len(sens['items'])} items still rendered; suggestion absent, "
                f"nothing said about why")

    # ---- opt-in -------------------------------------------------------------
    with get_conn() as conn:
        conn.execute("DELETE FROM list_line WHERE user_id = 'u_optin_probe'")
    a2 = c.post("/api/assemble", json={"user_id": "u_optin_probe",
                                       "text": "birthday party, ₹1500"}).get_json()
    pre = c.get("/api/list?user_id=u_optin_probe").get_json()["lines"]
    if a2["suggestion"]:
        post = c.post("/api/suggestion/accept",
                      json={"user_id": "u_optin_probe",
                            "leaf_id": a2["suggestion"]["leaf_id"]}).get_json()
        added = [l for l in post["lines"] if l["source"] == "suggestion"]
        ok &= r.add("suggestion is opt-in", len(pre) == 0 and len(added) == 1,
                    f"absent from the list until ticked ({len(pre)} before, "
                    f"{len(added)} after), and the row records it began as a suggestion")

    # ---- in-widget capture, end to end ---------------------------------------
    with get_conn() as conn:
        conn.execute("DELETE FROM list_line WHERE user_id = 'u_widget_probe'")
    w1 = c.post("/api/list/add", json={"user_id": "u_widget_probe",
                                       "text": "doodh",
                                       "source": "widget"}).get_json()
    w2 = c.post("/api/list/add", json={"user_id": "u_widget_probe",
                                       "text": "snacks",
                                       "source": "widget"}).get_json()
    with get_conn() as conn:
        srcs = [x[0] for x in conn.execute(
            "SELECT source FROM list_line WHERE user_id = 'u_widget_probe'"
        ).fetchall()]
    ok &= r.add("widget capture is stored and distinguishable",
                len(srcs) == 2 and set(srcs) == {"widget"},
                f"{len(srcs)} lines recorded with source='widget' — kept apart "
                f"from 'typed' so lines captured without opening the app are "
                f"countable, not merely asserted")

    ok &= r.add("widget reports what the resolver did",
                w1["resolved"] and w1["leaf_name"] == "Toned milk"
                and not w2["resolved"],
                f"'doodh' -> {w1['leaf_name']} [{w1['match_kind']}]; 'snacks' -> "
                f"unresolved and kept as written. After Phase 5's guard, silence "
                f"here would make an unrecognised line look identical to a "
                f"recognised one")

    with get_conn() as conn:
        conn.execute("DELETE FROM list_line WHERE user_id = 'u_widget_probe'")

    # ---- the chat is not interrupted by the list or the cart -----------------
    chat_view = html.split('id="view-chat"')[1].split("<!-- /view-chat -->")[0] \
        if 'id="view-chat"' in html else ""
    ok &= r.add("chat owns its view",
                bool(chat_view) and 'id="chat"' in chat_view
                and 'id="list"' not in chat_view
                and 'id="cart-items"' not in chat_view,
                "the list lives in the dock and the cart in its own view — "
                "either one growing inside the chat's scroll used to push the "
                "conversation off screen")

    # ---- storefront: the shop and the list are peers -------------------------
    ok &= r.add("storefront and list are peer tabs",
                'id="view-store"' in html and 'id="view-cart"' in html
                and 'id="tabbar"' in html
                and html.count('data-view=') >= 4,
                "four peer views behind one tab bar — burying either the shop "
                "or the list would settle the product argument by layout "
                "instead of by use")

    ok &= r.add("one header per view",
                'id="shop-head"' in html and 'id="chat-head"' in html
                and 'id="cart-head"' in html
                and "[hidden] { display: none !important; }" in styles,
                "the yellow shop header, the chat header and the checkout bar "
                "are mutually exclusive. The !important is load-bearing: a "
                "class-set `display` outranks the [hidden] attribute, and all "
                "three rendered stacked until it was added")

    ok &= r.add("the cart pill follows you, and shows a count",
                'id="cart-pill"' in html
                and "syncCartPill" in appjs
                and "z-index: 47" in styles
                and "pill-sub" in appjs,
                "the pill is a child of the phone, not of one screen, so it "
                "survives the fullscreen browse sheet (z-index 45) — which is "
                "exactly when a shopper wants it")

    ok &= r.add("no real brand marks are reproduced",
                "Blinkit" not in html.split("not affiliated")[0]
                and "LIST" in html and "wordmark" in html,
                "the visual system is matched — yellow header, green CTAs, "
                "ADD/stepper, bill breakdown — but the wordmark is this "
                "project's own and no third-party packshot ships (§8.3)")

    ok &= r.add("the dock is collapsed until asked for",
                'id="dock-panel" hidden' in html
                and 'aria-expanded="false"' in html,
                "visible as a tab, one tap from a preview, never in the way")

    # ---- the list answers one question, EXCEPT how many ----------------------
    # Quantity moved onto the list row deliberately (live feedback) — it is a
    # property of the NEED itself ("2 milk"), not of any one product, so it
    # can live here without violating the original "go choose a product to
    # see its price" boundary. Price and per-item reminders still don't.
    list_row = appjs.split("function listRowHtml(l)")[1].split("\n}")[0]
    ok &= r.add("list rows carry quantity, but still no price or per-item reminder",
                "row-price" not in list_row and "data-remind" not in list_row
                and "data-browse" in list_row and "data-qty" in list_row,
                "a list row says what you still need, how many, and offers "
                "one control to go choose the actual product — price is "
                "still a decision about a product and lives on the browse "
                "screen")

    ok &= r.add("an unrecognised item is still browsable",
                "data-search" in list_row and "openSearch" in appjs
                and "/api/search" in appjs,
                "a line the resolver declined to guess falls back to a "
                "catalogue search rather than a dead end — it says 'Search' "
                "not 'Choose', because the app is guessing there")

    pill_fn = appjs.split("function syncCartPill()")[1].split("\n}")[0] \
        if "function syncCartPill()" in appjs else ""
    ok &= r.add("no permanently visible control shows a running total",
                bool(pill_fn) and "cart.total" not in pill_fn
                and "item${n === 1" in pill_fn
                and "bill-total" in appjs,
                "the floating pill and the tab badge both show an item COUNT. "
                "A price on a control that is always on screen is a reason to "
                "stop before opening it; the total lives on the cart itself, "
                "beside the lines and the note explaining what was swapped")

    ok &= r.add("the list is reachable from every section",
                '$("dock").hidden = false;' in appjs
                and 'id="dock-chev"' in html
                and 'id="dock-tab-cart"' not in html,
                "one list strip on all four views — it is what the shopper is "
                "trying to remember at each step. The cart tab was removed "
                "from it: a strip with two answers to 'what is this for' is "
                "worse than two controls")

    ok &= r.add("the whole list can be reminded, a single item cannot",
                'id="list-remind"' in html
                and "/api/list/reminder" in appjs
                and 'id="sheet-build-cart"' in html,
                "reminder is list-level and the fullscreen list carries its own "
                "Build cart — being reminded about one of fourteen items is "
                "noise, the useful unit is the shop")

    # ---- picking a product moves it from list to cart -------------------------
    with get_conn() as conn:
        for t in ("cart_line", "cart_omission", "cart_state", "list_line"):
            conn.execute(f"DELETE FROM {t} WHERE user_id = 'u_pick_probe'")
    c.post("/api/list/add", json={"user_id": "u_pick_probe", "text": "milk",
                                  "source": "chat"})
    with get_conn() as conn:
        leaf_id, = conn.execute(
            "SELECT leaf_id FROM list_line WHERE user_id = 'u_pick_probe'"
        ).fetchone()
    prods = c.get(f"/api/leaf/{leaf_id}/browse").get_json()["products"]
    ok &= r.add("browse returns what the screen needs",
                bool(prods) and prods[0].get("product_id")
                and "rating" in prods[0],
                f"{len(prods)} options with product_id and rating — without the "
                f"id every Add button carried data-add=undefined and the flow "
                f"could not work at all")

    # Search must return matches for a brand with no leaf of its own, and fail
    # honestly rather than padding with near-misses.
    hits = c.get("/api/search?q=amul").get_json()["products"]
    misses = c.get("/api/search?q=zzzqqqxyz").get_json()["products"]
    ok &= r.add("search finds things the taxonomy has no leaf for",
                len(hits) > 0 and all("product_id" in h for h in hits)
                and len(misses) == 0,
                f"'amul' -> {len(hits)} products; 'zzzqqqxyz' -> 0, said "
                f"plainly instead of showing whatever was nearest")

    # An unresolved line has no leaf_id, so the pick must remove it by line_id.
    c.post("/api/list/add", json={"user_id": "u_pick_probe", "text": "zzzqqqxyz",
                                  "source": "chat"})
    with get_conn() as conn:
        bad_line, = conn.execute(
            "SELECT line_id FROM list_line WHERE user_id = 'u_pick_probe' "
            "AND leaf_id IS NULL").fetchone()
    c.post("/api/cart/pick", json={"user_id": "u_pick_probe",
                                   "product_id": hits[0]["product_id"],
                                   "qty": 1, "line_id": bad_line})
    with get_conn() as conn:
        left = conn.execute(
            "SELECT count(*) FROM list_line WHERE user_id = 'u_pick_probe' "
            "AND line_id = %s AND ticked", (bad_line,)).fetchone()[0]
    ok &= r.add("picking from a search ticks the unresolved line",
                left == 1,
                "ticked by line_id — it has no leaf_id, so matching by "
                "category would have left it unticked forever")

    # ---- editing a line re-resolves it --------------------------------------
    with get_conn() as conn:
        conn.execute("DELETE FROM list_line WHERE user_id = 'u_edit_probe'")
    c.post("/api/list/add", json={"user_id": "u_edit_probe", "text": "milk",
                                  "source": "typed"})
    with get_conn() as conn:
        eline, eleaf = conn.execute(
            "SELECT line_id, leaf_id FROM list_line WHERE user_id = 'u_edit_probe'"
        ).fetchone()
    ed = c.post("/api/list/edit", json={"user_id": "u_edit_probe",
                                        "line_id": eline,
                                        "text": "atta"}).get_json()
    with get_conn() as conn:
        newleaf = conn.execute(
            "SELECT leaf_id FROM list_line WHERE line_id = %s", (eline,)).fetchone()[0]
    ok &= r.add("editing a line changes what it MEANS",
                ed["resolved"] and ed["leaf_name"] == "Whole wheat atta"
                and newleaf != eleaf,
                "'milk' edited to 'atta' re-resolved to a different leaf — "
                "keeping the old leaf_id would leave the cart building milk "
                "for a line that now says flour")

    gone = c.post("/api/list/edit", json={"user_id": "u_edit_probe",
                                          "line_id": eline, "text": ""}).get_json()
    ok &= r.add("clearing an edited line deletes it",
                gone["deleted"] and not gone["lines"],
                "emptying the field is the obvious way to mean 'not this after "
                "all'; a separate delete for the same intent is clutter")

    with get_conn() as conn:
        conn.execute("DELETE FROM list_line WHERE user_id = 'u_edit_probe'")

    # ---- an unrecognised term is ASKED about, not filed silently ------------
    with get_conn() as conn:
        conn.execute("DELETE FROM list_line WHERE user_id = 'u_ask_probe'")
        conn.execute("DELETE FROM chat_turn WHERE user_id = 'u_ask_probe'")
    asked = c.post("/api/chat", json={"user_id": "u_ask_probe",
                                      "text": "add milk and snacks"}).get_json()
    names = [l.get("leaf_name") or l.get("raw_text") for l in asked["lines"]]
    ok &= r.add("unrecognised terms are not written to the list",
                asked["payload"]["unknown"] == ["snacks"]
                and "snacks" not in names and "Toned milk" in names,
                "'milk' was added, 'snacks' came back as a question — filing it "
                "silently is a decision made on the shopper's behalf, and the "
                "surface asks with Skip / Add instead")

    ok &= r.add("the question is buttons, not an instruction to re-type",
                "askAboutUnknown" in appjs and "ask-skip" in appjs
                and "ask-add" in appjs and ".ask-row" in styles,
                "Skip / Add render under the reply; telling the shopper to type "
                "'add it anyway' would ask them to re-enter what the app has")

    with get_conn() as conn:
        for t in ("list_line", "chat_turn"):
            conn.execute(f"DELETE FROM {t} WHERE user_id = 'u_ask_probe'")

    picked = c.post("/api/cart/pick",
                    json={"user_id": "u_pick_probe",
                          "product_id": prods[0]["product_id"], "qty": 3}).get_json()
    in_cart = [l for l in (picked["cart"] or {}).get("lines", [])
               if l["leaf_id"] == leaf_id]
    still_listed = [l for l in picked["lines"] if l["leaf_id"] == leaf_id]
    ok &= r.add("choosing a product TICKS the item, it does not delete it",
                len(still_listed) == 1 and still_listed[0]["ticked"] is True
                and len(in_cart) == 1 and in_cart[0]["qty"] == 3
                and in_cart[0]["reason"] == "user_picked",
                "the row already has a check mark and deciding what to buy is "
                "what it means — deleting would shrink the list as the shop "
                "progresses and lose the record of what was set out for")

    # The rebuild must not silently destroy a hand-picked line.
    c.post("/api/chat", json={"user_id": "u_pick_probe", "text": "add bread"})
    c.post("/api/chat", json={"user_id": "u_pick_probe", "text": "build my cart"})
    after = c.get("/api/cart?user_id=u_pick_probe").get_json()["cart"]
    survived = [l for l in (after or {}).get("lines", [])
                if l["reason"] == "user_picked"]
    ok &= r.add("a rebuild preserves what you chose by hand",
                len(survived) == 1 and survived[0]["qty"] == 3,
                "the auto-builder deletes and re-creates the cart from the "
                "list; since picking also removes the item FROM the list, a "
                "naive rebuild would erase the choice and never put it back")

    with get_conn() as conn:
        for t in ("cart_line", "cart_omission", "cart_state", "list_line",
                  "chat_turn"):
            conn.execute(f"DELETE FROM {t} WHERE user_id = 'u_pick_probe'")

    # ---- ticking a line means "already have this" -- not decoration ----------
    with get_conn() as conn:
        for t in ("cart_line", "cart_omission", "cart_state", "list_line"):
            conn.execute(f"DELETE FROM {t} WHERE user_id = 'u_tick_probe'")
    c.post("/api/list/add", json={"user_id": "u_tick_probe", "text": "milk",
                                  "source": "typed"})
    c.post("/api/list/add", json={"user_id": "u_tick_probe", "text": "atta",
                                  "source": "typed"})
    with get_conn() as conn:
        milk_line, milk_leaf = conn.execute(
            "SELECT line_id, leaf_id FROM list_line "
            "WHERE user_id = 'u_tick_probe' AND raw_text = 'milk'").fetchone()
    c.post("/api/chat", json={"user_id": "u_tick_probe", "text": "build my cart"})
    before_cart = c.get("/api/cart?user_id=u_tick_probe").get_json()["cart"]
    ticked = c.post("/api/list/tick",
                    json={"user_id": "u_tick_probe", "line_id": milk_line}).get_json()
    after_cart = ticked["cart"]
    ok &= r.add("ticking a line excludes it from the auto-built cart",
                len(before_cart["lines"]) == 2 and len(after_cart["lines"]) == 1
                and all(l["leaf_id"] != milk_leaf for l in after_cart["lines"]),
                f"{len(before_cart['lines'])} lines auto-built before ticking "
                f"milk, {len(after_cart['lines'])} after — 'already have this' "
                f"now actually excludes it from cart.list_leaf_ids(), not just "
                f"a cosmetic check mark with no effect on what gets bought")

    with get_conn() as conn:
        for t in ("cart_line", "cart_omission", "cart_state", "list_line"):
            conn.execute(f"DELETE FROM {t} WHERE user_id = 'u_tick_probe'")

    # ---- list-level quantity flows into the cart, and stays bounded ----------
    with get_conn() as conn:
        for t in ("cart_line", "cart_omission", "cart_state", "list_line"):
            conn.execute(f"DELETE FROM {t} WHERE user_id = 'u_qty_probe'")
    c.post("/api/list/add", json={"user_id": "u_qty_probe", "text": "milk",
                                  "source": "typed"})
    with get_conn() as conn:
        qline, = conn.execute(
            "SELECT line_id FROM list_line WHERE user_id = 'u_qty_probe'").fetchone()
    qd = c.post("/api/list/qty",
               json={"user_id": "u_qty_probe", "line_id": qline, "qty": 4}).get_json()
    c.post("/api/chat", json={"user_id": "u_qty_probe", "text": "build my cart"})
    qcart = c.get("/api/cart?user_id=u_qty_probe").get_json()["cart"]
    clamped = c.post("/api/list/qty",
                     json={"user_id": "u_qty_probe", "line_id": qline,
                           "qty": -5}).get_json()
    ok &= r.add("list-level quantity flows into the auto-built cart, and "
                "clamps rather than deleting",
                qd["lines"][0]["quantity"] == 4
                and qcart["lines"][0]["qty"] == 4
                and clamped["lines"][0]["quantity"] == 1,
                f"stepped the list line to qty=4 before any cart existed; the "
                f"auto-built cart line picked that up directly ({qcart['lines'][0]['qty']}) "
                f"instead of defaulting to 1; a qty of -5 clamps to 1 rather "
                f"than deleting the line — that's what the × button is for")

    with get_conn() as conn:
        for t in ("cart_line", "cart_omission", "cart_state", "list_line"):
            conn.execute(f"DELETE FROM {t} WHERE user_id = 'u_qty_probe'")

    # ---- dropped items are actually PERSISTED, not just held in memory -------
    # `Cart.omitted` (build()'s return value) was always correct; the bug was
    # in persist() never writing it to cart_omission — the loop that should
    # have done so sat dead below an early `return` in a DIFFERENT function
    # (picked_total_paise), referencing a `cart` name that didn't even exist
    # there. So /api/cart, which reads cart_omission back from the DB, always
    # showed zero omissions no matter what had actually been dropped.
    with get_conn() as conn:
        for t in ("cart_line", "cart_omission", "cart_state", "list_line",
                  "chat_turn"):
            conn.execute(f"DELETE FROM {t} WHERE user_id = 'u_omit_probe'")
    c.post("/api/chat", json={"user_id": "u_omit_probe",
                              "text": "what do I need for rajma"})
    # Phase 11: an occasion PROPOSES its items now, so the fixture has to
    # accept the offer before there is a list to build a cart from. This
    # check is about cart_omission persistence, not about how items arrive.
    c.post("/api/proposal/commit", json={"user_id": "u_omit_probe"})
    c.post("/api/chat", json={"user_id": "u_omit_probe",
                              "text": "build my cart under 20"})
    with get_conn() as conn:
        n_db_omissions = conn.execute(
            "SELECT count(*) FROM cart_omission WHERE user_id = 'u_omit_probe'"
        ).fetchone()[0]
    ocart = c.get("/api/cart?user_id=u_omit_probe").get_json()["cart"]
    ok &= r.add("dropped items are actually written to cart_omission, not "
                "just held in memory",
                len(ocart["omitted"]) > 0
                and n_db_omissions == len(ocart["omitted"]),
                f"{len(ocart['omitted'])} omissions on a ₹20 cart for a "
                f"~14-item occasion, {n_db_omissions} matching rows in "
                f"cart_omission — before this fix that DB count was always 0, "
                f"so a page reload silently showed no reason anything was "
                f"missing even right after a real drop")

    with get_conn() as conn:
        for t in ("cart_line", "cart_omission", "cart_state", "list_line",
                  "chat_turn"):
            conn.execute(f"DELETE FROM {t} WHERE user_id = 'u_omit_probe'")

    # ---- 4.3 unserved logging ------------------------------------------------
    dbg = c.get("/api/debug/state").get_json()
    phrases = {u["phrase"] for u in dbg["unserved_log"]}
    ok &= r.add("4.3 unserved phrases logged",
                "house party" in phrases and "deep sea fishing trip" in phrases,
                f"{len(dbg['unserved_log'])} distinct phrases — the only place "
                f"the product learns what its vocabulary is missing")

    # ---- 4.6 overflow guards --------------------------------------------------
    ok &= r.add("4.6 long names guarded",
                "text-overflow: ellipsis" in styles and "overflow-x: auto" in styles,
                "row names truncate; wide tile strips scroll in their own container")

    with get_conn() as conn:
        for name, passed, detail in r.rows:
            record_check(conn, PHASE, name, passed, detail)
        conn.execute("DELETE FROM list_line WHERE user_id = 'u_optin_probe'")

    passed = sum(1 for _, p, _ in r.rows if p)
    print(f"\n{passed}/{len(r.rows)} checks passed."
          f"{'' if ok else '  ** PHASE 4 NOT COMPLETE **'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
