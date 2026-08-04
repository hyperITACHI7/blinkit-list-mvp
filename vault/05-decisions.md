---
type: decisions
answers:
  - why is the resolver synonym-first
  - why is the embedding tier disabled
  - why does no model pick products
  - why are ratings synthetic
  - why did the no-groq-in-request rule change
  - why does the chatbot pivot to a product on off-topic questions
  - how does the live occasion fallback stay safe
updated: 2026-07-31
---

# 05 · Decisions

Each entry is a decision that **cost evidence to reach**. Re-opening one
without new evidence wastes the work that produced it.

---

## D1 · Deterministic decides, the model assists

The model does three jobs, no more: **classify intent** (Phase 6), **phrase
nudge copy** (Phase 3), and — as of Phase 7 — **propose candidate item names
for re-validation** ([[#D14]]). Resolution, gap detection, ranking, product
choice and budget arithmetic are all deterministic, in every phase.

The boundary is drawn at the reply, not the action: **chat replies are composed
from what the deterministic layer actually did**, so the assistant cannot say
*"added milk"* unless a row was written. The sentence is generated *from* the
row.

The one sentence a model may author is the chit-chat reply — no action was
taken, so no fact can be wrong — and even that is rejected if it contains a
digit, which structurally bars an invented price.

> Enforced by `verify_phase6.py`: fails if `cart.py` contains any model call.

---

## D2 · The resolver is synonym-first, not embedding-first

§7.1 of the architecture proposed embedding cosine as *the* resolver, with
`kothmir / dhaniya / coriander` as the flagship example. Phase 0 measured it
and the model has **no usable signal** for transliterated Hindi — see the
table in [[04-numbers#Phase 0 Hinglish probe]].

Cascade: `normalise → generic guard → exact → synonym → folded synonym →
trigram → (embedding, disabled) → unresolved`.

Only a hand-written synonym table can carry `atta` → *Whole wheat atta*. That
is not a limitation to engineer around; it is the finding.

---

## D3 · The embedding tier is OFF, on measured evidence

22% precision on real corpus strings — the worst tier by a wide margin
([[04-numbers#Resolver precision by tier]]). It produced `vegetables` →
*Spinach*, `fruits` → *Banana*, `grocery` → *Sugar*.

**It is not a threshold problem.** The correct matches scored *lower* than the
wrong ones, so no `EMBED_FLOOR` keeps the wins and drops the losses.

Disabled via `ENABLE_EMBEDDING_TIER = False`, deliberately reversible: §7.1
called embeddings "the AI core", and the evidence against that is worth
keeping visible rather than deleting.

⚠️ Do not re-enable without a fresh measurement.

---

## D4 · Agreement gate with source-independence collapse

A leaf joins an occasion when ≥2 **effective** sources vote for it. Sources
that share an origin collapse to one: `S3_embed` and any embedding-resolved
vote are the same evidence wearing two hats, and counting them twice
manufactures agreement.

`S1_recipe` (ground truth) and `S5_authored` (a stated requirement)
auto-accept alone. Sensitive leaves are rejected regardless of votes.

---

## D5 · Structural safety beats instructed safety

Where a rule can be enforced by structure, it is — a prompt instruction is a
request, a CHECK constraint is a guarantee.

| Rule | Enforced by |
|---|---|
| Nudge copy contains no digits | `CHECK (copy_text !~ '[0-9]')` in the DB |
| Copy names the right leaf | verbatim-name validation + `leaf_name_hash` key |
| Copy is occasion-neutral | `_OCCASION_WORDS` structural reject |
| The model cannot invent a category | it never sees a `leaf_id`; C1 taxonomy join |
| An unknown intent is not a new intent | label outside `INTENTS` → deterministic fallback |
| Suggestion is opt-in | absent from `list_line` until ticked |

---

## D6 · Three independent provenance axes

`product.provenance`, `product.price_provenance`, `product.rating_provenance`
are separate columns because they are separate claims. A **real** Open Food
Facts product with an **invented** price and an **invented** rating must never
render one badge implying all three.

Only 13 of 496 products are real ([[04-numbers#Catalogue and knowledge]]) —
OFF is a food-facts database, not a retail catalogue, so it has no prices and
no ratings at all.

**Ratings did not exist before Phase 6.** "Highest rated" needed a rating, and
there is no compliant source, so every rating is fabricated — deterministically
from `product_id` so carts stay reproducible, and badged `ILLUSTRATIVE RATING`
on screen.

---

## D7 · Category words resolve to nothing

`GENERIC_TERMS` (tier 0b) makes `food`, `snacks`, `groceries`, `vegetables`,
`fruits`, `items`, `products` resolve to **nothing**. They are L1/L2-level
words, not leaves — this is a taxonomy fact, not a hack.

Added after Phase 5 measured `food` → *Cat food* and `snacks` → *Dark
chocolate*. Together with [[#D3]] this cut the false-positive rate from 12.6%
to 4.2%.

---

## D8 · A metric whose query cannot run is not "wired"

§9 called the 60-day repeat rate "wired, value synthetic". It was neither —
`persona_history` had no timestamp, so the query could not be *expressed*.
Phase 5 added `bought_at` with deterministic synthetic values spanning 90 days
so the boundary is genuinely exercised.

The value is still 0%, for a stated reason: no persona purchase was authored as
a *consequence* of accepting a suggestion, so the join is empty by
construction. **The plumbing is real; the reading is not evidence.**

---

## D9 · Capture must not cost a context switch

The widget originally wrapped everything in one `role="button"` that opened the
app — so writing an item required a full-screen transition, making the widget a
*shortcut into* the app rather than **interception before app choice**, which is
the entire §8.2 claim.

Now two affordances: `.widget-open` (reads → opens the app) and `.widget-add`
(writes → **stays on the home screen**, raising a mock keyboard). Lines record
`source='widget'` so "added without opening the app" is countable.

> `verify_phase4.py` asserts `addFromWidget()` never touches `.is-active`.

---

## D10 · "No Groq in a request" was narrowed, not quietly dropped

Phase 4 promised in bold: *"No Groq call ever happens here."* Phase 6's
chatbot cannot be pre-generated, so `/api/chat` makes one live classification
call per message. **The sentence was rewritten rather than left standing.**

What still holds: page loads and every non-chat route are free and instant;
suggestion copy is still cache-only; the model still decides nothing; and chat
degrades to a keyword classifier (7/7 intents) when the free tier runs out.

---

## D11 · Test-set selection must be independent of the thing being tested

The obvious way to build a resolution test set — search the corpus for leaf
names — is worthless: it selects for strings that already match, so accuracy is
high by construction.

`phase5/probe_corpus.py` extracts by **purchase-context grammar only**
(`ordered X`, `packet of X`) and never reads `leaf`. Strings whose correct
answer is *"no such category"* are kept deliberately — they are the only way to
detect a resolver that guesses.

Same principle guards the synthetic sample: any input already registered as a
synonym is **excluded at run time** (23 of 46 were), because testing tier 2
against its own contents is exactly what produced the misleading 100%.

> `verify_phase5.py` reads `probe_corpus.py` and fails if it queries `leaf`.

---

## D13 · The occasion embedding tier is OFF, on the same evidence as D3

`phase3/engine.py:resolve_occasion()` had its own copy of the product
resolver's embedding fallback — same model, same `EMBED_FLOOR`, never subjected
to Phase 5's measurement. Found 2026-07-29: `matar paneer` → *Palak paneer*
(0.681), `kadhai paneer` → *Shahi paneer* (0.788), `biryani rice` → *Jeera
rice* (0.684) — all stated with the same confident phrasing as a correct
answer.

Disabled via `ENABLE_OCCASION_EMBEDDING_TIER = False`. First measurement on
33 hand-labelled phrases (independent of the `occasion` table): accuracy
87.9% → **100%**, false-positive rate 26.7% → **0%**. Exact and alias tiers
were already perfect; every failure was an embedding substitution.

**What was given up:** fuzzy rescue of near-miss phrases with no alias row.
Coverage gaps (`khichdi`, `biryani`, …) must be filled with real occasion data,
not guessed via embedding. See `PROMPT_fix_category_coverage.md` §1B.

⚠️ Do not re-enable without a fresh measurement — and check **every** resolution
path in the codebase, not just the one that was measured. This bug existed
because D3 was applied to `build/resolve.py` but nobody checked for a twin.

---

## D12 · Every outcome renders differently

Collapsing states into "no suggestion" throws away the design. Four assembly
outcomes and five block reasons each get their own sentence — except the
sensitive ones, where **the absence is the design**: the list renders in full,
the suggestion is missing, and nothing explains why. Silence needs no press
release.

---

## D14 · A second and third live Groq call, each narrowly scoped

D10 narrowed "no Groq in a request" to one live *classification* call per
message. Phase 7 adds two more live calls — not by loosening D10, but by
confining each to a branch that is already, structurally, a minority of
requests:

- **The occasion `unresolved` branch** (`phase7/live_suggest.py`). Reached
  only after `resolve_occasion()`'s full deterministic cascade
  (exact/alias/wrapper-strip) has already failed — strictly fewer requests
  than `classify()` sees, never the hot path. This is "RAG", reframed: not a
  document corpus (compliance-first sourcing already ruled that out — see
  `vault/START-HERE.md`), but a live version of `phase2/sources.py`'s
  `S2_llm` pattern — ask the model, then push every candidate through the
  SAME `resolve()` taxonomy join everything else uses
  (`cast_vote()`'s discard-if-unresolved, mirrored exactly). Anything that
  doesn't resolve is dropped, never shown, never guessed.
- **The chitchat branch** (`phase7/pivot.py`). `_phrase_chitchat()` was
  *already* a second live call reached only on chitchat (see D10) — Part B's
  pivot call replaces it on that same branch, it does not add a fourth call
  category.

Both stay inside the two structural guards everything else here already
uses:

1. **Taxonomy join (D5).** The live-fallback model never gets to write a
   `leaf_id` — it proposes free-text terms, `resolve()` decides. Exactly the
   same boundary chat's `add_items` path has always had.
2. **No digits (D5/D6, `copy_no_digits`-style).** The pivot validator
   (`phase7/pivot.py:validate_pivot`) rejects any line with a digit, the same
   guard `copy_layer.validate()` uses to block invented prices. Here it does
   double duty: a real-world fact with a date (a movie release date, a
   product's launch year) cannot be stated without a digit, so the existing
   guard blocks that fabrication too, for free — not a new mechanism built
   for this feature.

**What still holds, unchanged:** product/leaf choice remains 100%
deterministic in both new paths (`resolve()` and `pick_pivot()` decide,
never the model); `occasion_leaf` is never written to from the live
fallback — a single live pass is one `S2_llm`-equivalent vote, and `S2_llm`
never auto-accepts alone (D4), so the honest thing is to keep it ephemeral
(logged to `live_fallback_log` for a human to curate later) rather than
either silently minting a new `occasion` row or fuzzy-matching it to an
existing one (which would revive D13's disabled tier through the back
door). Page loads and every non-chat route remain free and instant.

---

## D15 · "Schedule delivery" moved from wireframe to real, on user request

`phased_architectureMVP.md` §8.1 scoped delivery-slot selection as a
**deliberate wireframe** — *"A checkout option, not a feature. Slots
render or don't; the remedy line stays visible."* That call was
correct *at the time*: v1 had no reason to build a real selection
mechanism for a screen nobody had used yet.

Live feedback changed that — a real user tried to select a slot and
correctly reported it as broken, because nothing was selectable. Phase 9
reverses the wireframe call: slots are now clickable, the choice is
persisted (`delivery_slot`, singleton per user) and re-validated
server-side on every write (`phase4/app.py:_slots_for()` — the same
seeded list the client was shown is what the server checks a selection
against, never the client's say-so alone).

**What stayed a wireframe, deliberately:** the slot TIMES themselves.
There is still no real delivery logistics behind them — only *which one
gets picked* became real, not *whether it's actually deliverable*. Same
boundary D1/D5 already draw everywhere else: the mechanism (a choice,
persisted, validated) is real; the underlying capability it represents
(real-world delivery capacity) is not, and isn't claimed to be.

**The precision was set twice and corrected twice** (2026-07-30, then
2026-08-04). First a 3-hour window, which was too coarse for a
10-minute-delivery service; then 15-minute marks, which were too fine —
offering `6:45` claims a precision no courier commits to. It is now
**whole hours across 7 dated days**, with today's already-passed hours
omitted.

The second correction removed a word as well as a tier. Every slot row
used to be captioned *"Guaranteed"*, which existed to paper over exactly
that over-claimed precision. Once an hour appears **only if it can be
delivered**, the list is the promise and the caption is redundant — so it
is stated once under the picker ("If the timeframe is available, the
product will be delivered.") rather than repeated per row. Fewer words,
and the claim is now true by construction instead of by assertion, which
is the same move [[#D12]] makes about silence.

⚠️ Seven dated days do not fit a pill row, so the day tabs became a
dropdown. Its `.select-hide` state must stay
opacity/transform/`pointer-events` — **not `display:none`**, which cannot
be transitioned and is why the first cut had no animation at all despite
one being asked for.

**Same reasoning extended "Remind me" back to its original scope.** §8.1
had *already* called this one "Build (UI + state)" — a real feature —
but it shipped as a hardcoded "tomorrow 9am" stub regardless of what was
tapped. Phase 9 first implemented it with a "3 presets + a native
`datetime-local` input" picker, then replaced that same-day on design
review: a raw OS date input is the one place this app dropped its own
"no native form chrome" discipline (`.keyboard` hand-builds a mock
keyboard specifically so typed text never shows one either). The picker
is now a relative "In 1 hour" chip plus day tabs (Today/Tomorrow) and a
scrollable hour-chip row — real per-hour precision, built entirely from
`.chip`/`.pill`, the same components the rest of the app already uses.
Still the same `list_reminder`/`POST /api/list/reminder` backend that
already existed and already accepted any timestamp — only the frontend
ever needed to change, twice.

**"Early payment" is new territory, not a reversal of anything** — §8.1
never scoped it at all. It follows the same honesty discipline as every
synthetic price and rating in this app (D6): a method CHOICE (UPI / Card
/ COD), never a payment form — no card or UPI-ID field exists anywhere in
the markup — and `amount_paise` is always computed server-side from the
live cart (`phase4/app.py:api_payment_confirm()`), never accepted from
the client, so a receipt can never assert a number the server didn't
itself compute. A payment claim is invalidated the instant the cart it
was for changes (`cart.rebuild_if_exists()`, plus the two direct
cart-mutating routes that bypass it) — the same "cart is a view of the
list, not a separate document" principle [[06-gotchas#G5]] already
established, applied one layer up.

**Known residual gap, not closed by this decision:** the no-digit guard
blocks *dated* fabrications specifically. It does not guarantee the pivot
line never leaks any fact about the user's actual question — a model could
still write something true-but-undated ("it's already out") without
tripping the digit check. Logged honestly in `vault/07-open.md` rather than
implied to be fully closed.

---

## D16 · Apparel scope reversed, and "I don't recognise that" retired

**This overrides the apparel half of [[#D6]]'s scoping.** [[08-taxonomy]]
previously recorded that `Fashion & accessories` deliberately stopped at
Jewellery / Innerwear / Bags because Blinkit sells no full apparel, and
that inventing a clothing catalog "would misrepresent what a real
Blinkit-style app stocks." That was a defensible call and it is now
reversed on the user's explicit instruction: the MVP's catalog is allowed
to exceed Blinkit's real one.

The reversal is narrow and its cost is named. What was true stays true —
every synthetic product, price and rating is still badged, and the
provenance columns still make three separate claims separately ([[#D6]]).
What changed is only the *scope* of what the taxonomy covers. A reader
should no longer read the leaf list as a claim about Blinkit's real
inventory; it is the MVP's own catalog.

**The standing goal is stronger than the taxonomy alone can deliver:** the
app should never answer "I don't recognise that category." Three
mechanisms carry it, in order:

1. **The taxonomy answers if it can.** `phase10/category.py` resolves L1/L2
   names through exact → alias → trigram, the same cascade shape
   `build/resolve.py` uses one level down. Until Phase 10 the app could
   only resolve a LEAF, so a category name had no branch to land in at
   all — it classified as `add_items` and failed, or as chitchat and got a
   sales pivot. Neither was an answer.
2. **The live fallback answers if the taxonomy can't.** [[#D14]]'s
   `live_suggest` was previously reachable only from the `occasion`
   branch, so in practice it almost never ran. Its reach is now wider —
   every "no idea what that is" branch shares one path. **Its guarantees
   are unchanged and were in fact tightened:** candidates must now resolve
   `exact` or `synonym`, never `trigram`. A trigram rescue is a typo
   correction when a human typed the word; when the MODEL invented it for
   a domain we don't stock, it is [[#D3]]/[[#D13]]'s failure mode arriving
   through a new door — measured live, "gym equipment" was answered with
   *Dinner plates*.
3. **An honest refusal answers when neither can** — naming the nearest
   real section, or naming none if none is genuinely close. Deliberately
   **not** a pivot: making the sales persona the catch-all for "I didn't
   understand" is what made the assistant read as having one product it
   wanted to sell.

**A category with no products is a stock fact, not a resolution failure.**
"We don't stock that shelf yet" and "there is no such shelf" are different
sentences and the shopper gets the accurate one. Nothing new was needed to
support it: `list_line` only ever needed a `leaf_id`, and `cart.py` already
recorded `omit_reason='no_products'` ([[06-gotchas#G15]]).

**What is NOT claimed (D16):** that every L3 category Blinkit has is present.
Completing that would mean scraping their catalogue, which the standing
constraints forbid ([[START-HERE#Standing constraints]]). The 47 leaves
added here are authored from general knowledge of Indian quick-commerce,
not harvested. Remaining coverage is tracked in [[07-open#O11]] as
standing work rather than implied to be done.

---

## D17 · Generated items are PROPOSED, never written

The occasion branch used to resolve a dish and write all ~15 items to
`list_line` in the same turn, announcing it after the fact — *"I've put
them on your list."* The live RAG fallback did the same, with items a
model had proposed. In both cases the shopper's only correction was
deleting rows from a list they never agreed to.

Every generated set now goes to `list_proposal` and renders as a tick
list. **Nothing reaches `list_line` until "Add selected".** Unticked items
are discarded outright — not remembered, not deferred.

This is [[#D9]]'s principle at the other end of the funnel. D9 was about
capture being cheap; this is about capture being *chosen*. It is also the
overdue completion of Phase 8: `/api/occasion/draft/commit` has accepted a
`leaf_ids` subset since the day it was written, with a docstring reading
*"the per-item checkbox UI the plan deferred"*. The backend was waiting
for this.

**Why a proposal is NOT the Phase 8 draft, despite the overlap.**
`occasion_draft` carries a multi-turn wizard, and
`draft.py:_handle_awaiting_selection()` intercepts every following turn —
anything not recognised as `add X` / `remove X` / `clear` is answered by
re-rendering the draft. That is correct for a wizard mid-conversation and
wrong for a tick list: typing *"build my cart"* straight after a rajma
list would be swallowed and answered with *"Not sure what you mean —
Here's your rajma list: …"*. So `list_proposal` is deliberately **inert**:
storing one changes nothing about how the next message routes. Two tables,
because they are two different things — one is conversation state, the
other is an offer.

**The reply shrank, and that is half the fix.** It used to name six items
inline and hide the rest behind *"and 10 more"* — the remainder was
unreachable without leaving the chat. Names now live in the tick list
where every one is visible and individually refusable. Two things stay in
prose on purpose: the draft's **₹ total** (a fact about the whole set that
no per-row control carries) and the **over-budget items**, which are not
in the tick list at all and which [[#D6]] forbids dropping silently.

**Ticked by default.** These are items the engine says the occasion needs,
so unticking the two you have at home beats ticking thirteen you don't.
The commit is still explicit, so the default costs nothing but keystrokes.

**The client picks from the offer, it does not define the offer.**
`proposal.commit()` intersects the requested `leaf_ids` with the stored
proposal, so a surface cannot write a leaf that was never offered — the
same rule `/api/slots/select` applies to delivery slots ([[#D15]]).

⚠️ **The same ✓ glyph means two different things, and that is deliberate.**
In the tick list it means *"add this"*; on a list row it means *"I already
have this, don't buy it"* ([[02-schema]] `list_line.ticked`). They are
never on screen at the same time — the tick list lives in the chat bubble
and disappears the moment it is committed. Committed items therefore
arrive **unticked**, which is verified: 13 items committed, `ticked=false`
on every one. Making them share a control was the alternative and it is
worse — a shopper would have to learn that ticking means "buy" until you
press a button, then means "don't buy".

---

## D18 · §8.2 narrowed: the app may name itself, nobody else appears

§8.2 said *"generic labels only — reproducing real competitor marks is a
trademark exposure with no argumentative gain"*, and `verify_phase4.py`
enforced it as **"the string `Blinkit` must not appear before the
disclaimer"**. On request (2026-08-04) the fake phone now carries a Blinkit
app icon.

That is narrower than it looks. The rule was protecting against putting
*other companies'* marks in the frame; it was written in a way that also
excluded the one company this prototype is **about**. A Blinkit concept you
launch from a generic icon called "Store" tests nothing about where the
product actually sits on someone's home screen — which is §8.2's own
argument, "interception before app choice". The icon is the thing being
argued about.

What still holds, and is now what the check actually asserts: the other
seven icons stay generic filler, **no rival mark** (Zepto, Instamart,
BigBasket, Swiggy, Zomato, Amazon, Flipkart, DMart, JioMart…) appears
anywhere, and the **"not affiliated with Blinkit"** disclaimer ships in the
frame. Every price, rating and product remains badged synthetic ([[#D6]]).

⚠️ The old check would have passed a page containing "Zepto" as long as it
sat after the disclaimer — it was matching one hardcoded string, not the
rule. The replacement checks the rule.

---

## D19 · The app has to run somewhere that isn't this laptop

Deploying (2026-08-04) surfaced that the MVP could only ever run on the
machine that built it, in four separate ways:

1. **`build/config.py` called `SystemExit` at import** when the parent
   project's `.env` was absent, and read `DATABASE_URL` only from that
   file. Now: `os.environ` first, `.env` as the local fallback, failure only
   when neither has it. Local behaviour is byte-identical.
2. **The Groq client lived in the parent project.** Vendored to
   `MVP/lib/phase0/llm/groq_client.py`, mirroring the package path so no
   call site changed. `add_parent_to_path()` still puts the real parent
   first — the vendored copy is only reached when there is no parent, so
   the "one key, one rate-limiter" rule ([[#D14]]) is unchanged locally.
   ⚠️ Two copies now exist; drift is invisible locally and only appears in
   production. Change one, change the other.
3. **`embedder()` loaded a ~90 MB model that nothing reads.** Both tiers
   are off ([[#D3]], [[#D13]]) and `verify_phase7.py` already passed
   `embedder=None` throughout at 19/19. It now returns `None` while the
   flags are false, which keeps `torch` and `sentence-transformers` out of
   `requirements.txt` entirely — the difference between fitting a small
   container and not. Re-enabling a tier means restoring the load **and**
   the dependency.
4. **`preflight()` only ran under `if __name__ == "__main__"`**, which
   gunicorn never executes — a deployed copy would have served a database
   with no tables. `wsgi.py` calls it and refuses to boot if it fails.

**Seeding.** The build scripts need the parent's mined corpus and live Groq
calls, so they cannot run on the host. `deploy/seed.sql` is a
`pg_dump -n mvp` (~3.5 MB) loaded once. It excludes `public.raw_mentions` —
the parent's corpus is not ours to redistribute and nothing at runtime
reads it. `preflight()` now also creates the `vector` and `pg_trgm`
extensions, which `build/setup_db.py` used to be the only thing doing.

⚠️ **The word "guaranteed" was removed from the surface, not from
reality.** Nothing about deployment makes the delivery slots real — see
[[#D15]].

**The database is on Neon, not Render.** Render allows one free Postgres per
account and deletes it after 90 days; a blueprint declaring a second one
fails outright and cancels the web service with it. Neon's free tier has
pgvector and no expiry. Nothing in the app changed to allow this — every
table it owns is already namespaced into the `mvp` schema, so any Postgres
with `vector` and `pg_trgm` will do. Render runs the web service only.

⚠️ **`get_conn()` sends `search_path` in the connection STARTUP packet**
(`options=-c search_path=mvp,public`), not only as a `SET` afterwards. This
is load-bearing the moment a pooler is involved. The connection is
autocommit, so under **transaction-mode pooling** (Neon's `-pooler` host,
PgBouncer, Supabase's 6543) each statement is its own transaction and can
land on a different backend than the `SET` did — the `SET` silently stops
applying and every unqualified table name fails to resolve. Locally the two
forms are indistinguishable, so this would only ever have shown up in
production. Removing the `options=` argument means switching to a direct,
non-pooled host.
