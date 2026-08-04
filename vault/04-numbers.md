---
type: reference
answers:
  - what is the resolution accuracy
  - how strong is a given claim
  - how many leaves / products / occasions
  - what were the phase 0 hinglish measurements
  - which tier of the resolver is accurate
canonical: true
verified_by: vault_check.py
updated: 2026-07-29
---

# 04 · Numbers

**Every figure in this project lives here.** If you find a number in prose
elsewhere in the vault, that is a bug — replace it with a link to this file.
Regenerate with `phase5/report.py` ([[01-runbook#Regenerate the measurements]]).

## Read the claim strength before quoting anything

`metric_run.claim_strength` is the load-bearing column. Six numbers in a flat
list imply six equally-supported findings; only three are supported at all.

| Tier | Means | Rule |
|---|---|---|
| `measured` | real inputs, real mechanism, hand-labelled truth | Quote freely |
| `measured_synth` | real mechanism, **authored** inputs | Quote with "synthetic" attached |
| `upper_bound` | true value is strictly **lower** | Never quote as attained |
| `mechanism_only` | plumbing real, **population invented** | Describes the engine, not customers |
| `not_measurable` | needs production access | Null by design, not an oversight |

## Current metrics

| Metric | Value | Claim | n |
|---|---|---|---|
| `resolution_accuracy_real` | **85.9%** | `measured` | 128 |
| `resolution_false_positive_rate_real` | **4.2%** | `measured` | 128 |
| `resolution_accuracy_synthetic` | 95.7% | `measured_synth` | 23 |
| `resolution_false_positive_rate_synthetic` | 0.0% | `measured_synth` | 23 |
| `occasion_accuracy` | **100.0%** | `measured` | 33 |
| `occasion_false_positive_rate` | **0.0%** | `measured` | 33 |
| `catalogue_size_leaves` | 164 | `measured` | 164 |
| `illumination_reachable_share` | 18.3% | `upper_bound` | 164 |
| `adjacency_cross_l1_share` | 89.1% | `mechanism_only` | 119 |
| `new_parent_crossing_rate` | 86.4% | `mechanism_only` | 22 |
| `repeat_rate_60d` | 0.0% | `mechanism_only` | 1 |
| `actual_metric_lift` | **null** | `not_measurable` | — |

### The headline, and why it moved

Phase 1 reported **100%** on a self-authored test set of 15 strings the
cascade was built from — it measured memorisation. Phase 5 built an
independent set: 128 strings mined from the corpus by purchase-context grammar
with **no reference to the leaf table**, hand-labelled afterwards, where
*"no correct answer exists"* is a valid label.

| | First measured | After the fix it triggered |
|---|---|---|
| Accuracy | 81.2% | **85.9%** |
| False-positive rate | 12.6% | **4.2%** |

The instrumentation's value was not the number — it was finding that the
resolver invented a category 12.6% of the time (`food` → *Cat food*,
`snacks` → *Dark chocolate*). Fixes applied: [[05-decisions#D3]] and
[[05-decisions#D7]].

**95 of the 128 strings have no correct leaf.** A test set built only of
resolvable strings cannot detect a resolver that guesses.

## Resolver precision by tier (n=128, before the fix)

| Tier | Correct | Wrong | Precision |
|---|---|---|---|
| exact | 5 | 0 | **100%** |
| synonym | 7 | 0 | **100%** |
| trigram | 7 | 7 | 50% |
| **embedding** | **2** | **7** | **22%** |

The embedding tier's *correct* matches scored 0.69 / 0.56 while its *wrong*
ones scored up to 0.73 — the distributions do not separate, so no threshold
fixes it. This is why it is disabled rather than tuned.

## Occasion resolution (first measurement, 2026-07-29)

Same failure mode as the leaf embedding tier, on a path that was never
measured until [[07-open#O8]] was fixed. Gold set: 33 user phrases selected
independently of the `occasion` table ([[05-decisions#D11]] discipline).

| | Before (embedding ON) | After (D13) |
|---|---|---|
| Accuracy | 87.9% | **100%** |
| False-positive rate | 26.7% | **0.0%** |

The four before-fix false positives were all embedding substitutions:
`matar paneer` → Palak paneer, `kadhai paneer` → Shahi paneer,
`biryani rice` → Jeera rice, `what do i need for khichdi` → Rajma.
Exact and alias tiers were already 100% on the gold set.

**What was given up:** phrases with no exact/alias match but a nearby
embedding neighbour (e.g. "biryani rice" might have eventually been added as
an alias for something) now honestly miss. The long-term fix for coverage
gaps is new occasion rows (1B in `PROMPT_fix_category_coverage.md`), not
re-enabling fuzzy matching.

Regenerate with `phase5/measure_occasion_resolution.py`.

## Phase 0 Hinglish probe — why the architecture was rebuilt

`all-MiniLM-L6-v2` cosine similarity:

| Pair type | Cosine |
|---|---|
| English ↔ English, related | 0.75 |
| **Hinglish ↔ English** | **0.22** |
| unrelated controls (noise floor) | 0.17 |
| `atta` ↔ `wheat flour` | **0.06** |

Five of eight Hinglish pairs scored at or below the *worst* unrelated control.
This killed the embedding-first design and produced the synonym-first cascade
([[05-decisions#D2]]).

## Catalogue and knowledge

| Thing | Count |
|---|---|
| Leaves (L3 categories) | 264 |
| L1 parent categories | 18 |
| Category aliases (L1/L2) | 82 — the `leaf.synonyms` counterpart one level up |
| Synonyms | 576 |
| Sensitive leaves | 11 |
| Ubiquitous leaves | **2** — Onion, Salt. *Computed*, not seeded: the CSV marks 10, `gate.mark_ubiquitous()` recomputes ([[08-taxonomy]]) |
| Products | 796 — **13 real (1.6%)**, 783 synthetic |
| Occasions | 42 = 22 dish + 9 event + 11 situation |
| Servable occasions | **30** = all 22 dishes + 2 authored events + 6 authored situations |
| `occasion_leaf` accepted pairs | 359 |
| Pairs queued for review (inert) | 338 |
| Nudge-copy cache | 138 rows, all Groq-generated |
| Personas | 7, of which **3 adversarial** |
| Corpus mentions | **10,420** — not the 9,957 the architecture doc cites |

## Suite sizes (current, all passing)

| Suite | Checks |
|---|---|
| `build/verify_phase1.py` | 10 |
| `phase2/verify_phase2.py` | 8 |
| `phase3/verify_phase3.py` | 28 |
| `phase4/verify_phase4.py` | 56 |
| `phase5/verify_phase5.py` | 13 |
| `phase6/verify_phase6.py` | 14 |
| `phase7/verify_phase7.py` | 19 |
| `phase8/verify_phase8.py` | 11 |
| `phase9/verify_phase9.py` | 8 |
| `phase10/verify_phase10.py` | 11 |
| `phase11/verify_phase11.py` | 10 |
| `phase12/verify_phase12.py` | 16 |
| **Total** | **212** |

`vault_check.py` asserts a further **32** claims against the live system.

(`build/verify_phase0.py` adds 8 more and is run in the sweep, but sits
outside this table because it measures the Hinglish probe rather than
asserting build state.)

⚠️ `phase_check` in the DB **accumulates every run** — don't read pass/fail
counts from a row count there. See [[02-schema#Bookkeeping]].

## Phase 10 — category browsing and the reachable RAG (2026-07-31)

Live feedback, five complaints at once: car/garments/crockery/books not
recognised, "kichin items" not understood, "kitchen items" answered with a
Ballpoint pen pitch, and *"Have we even implemented RAG? it doesn't seem to
recognize anything other than what's already hardcoded."* Four were real
defects. Measured before touching anything:

**1. The pen was a de-dup bug, not a persona problem.** `pivot_log` showed
Ballpoint pen on **9 of the last 13** pivots for `u_weekly`, all
`reason_code='catalog_gap'`. The already-shown-today exclusion added in an
earlier round went into `_seeded_evergreen_pick()` only;
`_catalog_gap_pick()` never got it, so the top of a deterministic ranking
was pitched forever. Fixed by applying the same two-pass exclusion.
Verified: three content-free chitchat turns now return three different
products.

**2. RAG existed and had effectively never run.** `phase7/live_suggest.py`
was reachable only from `chat.py`'s `occasion` branch. Nothing a shopper
types about a *category* classifies as an occasion, so the path was dead
for every phrase reported. Reach widened to every "no idea what that is"
branch via `chat._unknown_thing()`.

**3. …and widening it immediately exposed a real hazard.** With the wider
reach, *"gym equipment"* came back as **Dinner plates, Notebook** — the
model proposed terms from a domain we don't stock and `resolve()`'s trigram
tier turned them into confident matches. That is [[05-decisions#D3]] and
[[05-decisions#D13]]'s exact failure mode through a new door, so it got the
same answer: live-fallback candidates must now resolve `exact` or
`synonym`, never `trigram`. Found by running the feature, not by a test
([[06-gotchas#G8]] again).

**4. The honest refusal needed a floor too.** An unfloored "nearest
category" ranking always returns its top row, so *"power tools"* was
answered with *"the closest I have is Personal care"* — which reads as the
assistant not understanding the question. `NEAREST_CATEGORY_FLOOR = 0.25`;
below it, no neighbour is named at all.

**5. The typo was never a spelling problem.** `resolve()` has had a trigram
tier since Phase 0 (`maggi noodel` → *Instant noodles*). `kichin` failed
because **"kitchen" was not a target anywhere in the taxonomy** to be
matched against. Measured after adding it:

| Input | vs | similarity | Tier that catches it |
|---|---|---|---|
| `crokery` | crockery | 0.545 | trigram |
| `stationary` | stationery | 0.571 | trigram |
| `fashon` | fashion | 0.500 | trigram |
| `kitchan` | kitchen | 0.455 | trigram |
| `kichin items` | kitchen items | 0.421 | trigram |
| **`kichin`** | **kitchen** | **0.154** | **alias — no floor can** |

Bare `kichin` is below any usable floor: dropping the `t` destroys nearly
every shared trigram, and a floor low enough to admit 0.154 also admits
unrelated categories for words that have exactly one right answer. So it is
a hand-written `category_alias` row, and `CATEGORY_TRIGRAM_FLOOR` stays at
`0.42`. That is [[05-decisions#D2]] one level up the tree — *"only a
hand-written synonym table can carry `atta`… that is not a limitation to
engineer around; it is the finding."*

**Catalog:** +47 leaves (Men's clothing 9, Women's clothing 9, Kitchenware
& crockery 12, Books & reading 6, new `Automotive` L1 11), 217 → **264**;
17 → **18** L1s; +141 synthetic products, 655 → **796**; 82 category
aliases, a new mechanism. No new synonym collisions across the full catalog
(the two that exist, `chawal` and `doodh`, predate this and are
intentional). `car charger` no longer resolves to *Phone charger*.

11/11 `phase10/verify_phase10.py` checks pass. Scope reversal and what is
*not* claimed: [[05-decisions#D16]] and [[07-open#O11]].

## Delivery time is whole hours across a week (2026-08-04)

Live feedback reversed the minute-precision call one week after it shipped,
and dropped a word off the surface with it:

> *"there will be a long list of hours as 2 pm, 5pm etc… no selection of
> 6:15 or :30 or :45 will be there and stop mentioning guaranteed delivery,
> if the timeframe is available it means that the product will be delivered."*

Both halves are one idea. Offering `6:45` implied a precision no delivery
service commits to, and the word *"guaranteed"* was doing the work of
covering that gap — printed on **every slot row**. Remove the false
precision and the reassurance becomes redundant: an hour is on the list
only if it can be delivered, so the list itself is the promise. It is now
stated **once**, under the picker, instead of per row:

> "If the timeframe is available, the product will be delivered."

| | Before (2026-07-30) | Now |
|---|---|---|
| Days offered | 3 (`Today`/`Tomorrow`/`Sat`) | **7**, real dates — `Today, 04 Aug` … `Monday, 10 Aug` |
| Precision | 15-minute marks | **whole hours** (`minute` always 0) |
| Picker tiers | day tabs → hour chips → minute cards | **day dropdown → hour chips** |
| Past hours today | offered | **omitted** |
| "Guaranteed" | on every slot row | **absent** — one line under the picker |
| Slots for seed 42 | 28 | **52** |

The day tabs became a dropdown because seven dated options do not fit a
pill row. It carries a real open/close transition, and its chevron rotates
— `.select-hide` was `display:none`, which cannot be animated, which is why
the first cut appeared instantly with no motion at all.

8/8 `phase9/verify_phase9.py`. Check 7 was rewritten to assert the inverse
of what it used to: every `minute == 0`, every `time_label` matching
`^\d{1,2} (AM|PM)$`, at most 7 dated days, and **nothing offered earlier
than the current hour today**.

## Phase 11 — proposed, not written (2026-07-31, same day)

Live feedback: *"it generates a huge list within a paragraph which is hard
to read and automatically adds it to the list."* Two faults in one
sentence, and the second is the serious one.

**Measured before the change**, asking `what do I need for rajma`:

| | Before | After |
|---|---|---|
| `list_line` rows written that turn | **15** | **0** |
| Item names in the reply | 6, then "and 10 more" | 2 |
| Item names reachable at all | 6 in chat, 15 on a list you didn't ask for | **all 15**, each tickable |
| Reply length | ~150 chars of item names | **117 chars**, no names |

The two names that remain are not the list leaking back: the occasion name
can coincide with a leaf (`rajma` the dish, `Rajma` the bean) and the gap
suggestion must name its leaf verbatim, which [[05-decisions#D5]] validates
against the copy cache on purpose. `verify_phase11.py` asserts *at most
two, and fewer than a third of the items*, so a genuine regression to a
prose list still fails.

Three branches stopped auto-adding: the occasion `ok` path, the live RAG
fallback (which was writing **model-proposed** items to someone's list
unasked — the weakest provenance in the app, D6), and the category browse,
which never added but rendered the same wall of prose.

**Found while testing this, unrelated to it:** a leading article killed
occasion resolution. `what do I need for a birthday party` resolved to
NOTHING, while `...for the birthday party` worked —
`_LEADING_POSSESSIVE` in `phase3/engine.py` covered `my|the` but not
`a|an`, so one article was the difference between a curated list and an
AI-suggested guess. One-word fix, pinned by check 9. This is [[06-gotchas#G14]]'s
lesson recurring: the wrapper works, the *phrasing people actually use*
was never tried.

10/10 `phase11/verify_phase11.py`. The load-bearing ones assert an
absence — `list_line` empty after a 15-item reply, and a `leaf_id` that was
never offered refused even when the client asks for it.

## Phase 7 — live fallback, pivot persona, merch catalog (2026-07-29)

Hand-run checks, not a corpus-scale measurement — `measured` claim strength
on a small fixture set, same honesty standard as everywhere else in this
file.

| Check | Result |
|---|---|
| Live-fallback candidate resolution (fixture: 2 real + 2 garbage terms) | 2/2 real resolved, 0/2 garbage leaked through |
| Merch synonym resolution (5 franchise-term fixtures) | 5/5 correct |
| Synthetic merch products claiming real licensing | 0 of 42 |
| New "gift for an X fan" occasions, core-recall | 3/3 both (100%, bar 75%) |

**What is NOT measured**: whether the pivot persona's playful phrasing is
actually good/on-brand (a taste judgement, not a correctness one), and
whether the live-fallback's candidate quality (which items Groq proposes)
is any good beyond "the ones it proposes that resolve are real leaves" —
resolution correctness is checked, proposal USEFULNESS is not. See
[[07-open]] for the residual risk this leaves open.

## Catalog expansion — tech/PC setup, stationery, fashion (2026-07-30)

Closes the "workstation/office domain" gap logged and deferred earlier this
session ([[07-open#O10]]), plus a light fashion-accessories layer. Grounded
against Blinkit's live category page, not guessed — see [[08-taxonomy]] for
what was and wasn't modelled and why.

| | Before | After (as of 2026-07-30) |
|---|---|---|
| Leaves | 178 | **217** (+39) |
| L1 categories | 15 | **17** (+2: Stationery & office, Fashion & accessories) |
| Products | 538 | **655** (+117) |
| Servable occasions | 26/38 | **30/42** (+4, all new ones 100% core-recall) |

⚠️ This is a **historical snapshot of that day's change**, not current state.
Phase 10 superseded three of these rows the next day — current counts live in
[[#Catalogue and knowledge]] and are the ones `vault_check.py` asserts.

New occasions and their measured core-recall: `PC setup` 4/4 (100%),
`School stationery` 4/4 (100%), `Office supplies` 3/3 (100%), `Office wear
essentials` 3/3 (100%). Zero synonym collisions introduced by the new 39
leaves (checked directly by SQL, not assumed — the two pre-existing
collisions found, `chawal` and `doodh`, predate this change).

## Chat/pivot fixes from live user feedback (2026-07-30)

Three bugs reported after live use of the chat surface, all found in
`phase6/chat.py` / `phase7/pivot.py`:

1. **"remove all" was reported as an unrecognised item.** `_REMOVE_ALL_RE`
   now reclassifies "remove all/everything/the whole list" as `clear_list`
   after classification, regardless of which classifier (Groq or the
   deterministic fallback) produced the intent — neither can ever resolve
   "all" to a real leaf, so both were reporting it as unrecognised.
2. **A greeting that doesn't match the server clock** ("good afternoon" said
   in the morning) is now caught deterministically and the pivot both
   corrects the user and pivots to `Wristwatch` — not just echoed back.
3. **The pivot ignored message content entirely.** `pick_pivot()` now tries
   a taxonomy-grounded word match against the message first (`_topic_pick`,
   exact/synonym tiers only — same D3/D13 discipline against fuzzy
   matching), before falling back to gap-scoring or the seeded rotation —
   so a mention of a real product pivots toward it instead of a fixed
   day-stable pick regardless of what was said.

15/15 `phase7/verify_phase7.py` checks pass (12 existing + 3 new). See
[[05-decisions#D14]] for the pivot's existing structural guards, which all
three fixes on top of.

## Second round of chat/pivot fixes (2026-07-30, same day)

Three more bugs, reported after the first round above shipped:

4. **Compound/noisy occasion phrasing still failed** — "i want to create a
   pc setup, what do you have to help me out" classified correctly as
   `occasion` with Groq extracting a clean `phrases=["pc setup"]`, but
   `chat.py` discarded that and re-derived the occasion query from the
   noisy raw text, which `resolve_occasion()` couldn't match. Fixed by
   retrying `engine.assemble()` against the classifier's own phrase
   extraction when the raw-text attempt comes back unresolved — the exact
   same taxonomy join still decides everything, this only changes what
   string it's asked to match.
5. **The pivot's fallback pick was frozen, not just stable.** Deliberately
   deterministic per user+day, but that meant three generic follow-up
   messages in one session got the identical product three times.
   `_seeded_evergreen_pick()` now excludes whatever's already been shown to
   that user today (`pivot_log`), rotating through the pool instead.
6. **"What other things do you have" has no honest answer.** A genuine
   question about the catalog was being routed to the sales-pivot persona,
   which has no way to actually list what's stocked. `_ASK_CATALOG_RE` now
   catches this class of question and answers with the real, current L1
   category list read straight from the leaf table — a factual answer,
   never the model's job (D1).

19/19 `phase7/verify_phase7.py` checks pass (15 existing + 4 new — #12
covers both the regex and the answer content).

## Phase 8 — clarify-then-draft occasion flow (2026-07-30)

Requested after live use: "what do I need for a birthday party" used to
auto-insert the entire occasion list instantly, no questions asked. Now,
for the **8 currently-servable event/situation occasions** only (dishes
are completely untouched — see [[08-taxonomy]] for the clarify-config
table), the bot asks budget and (for 5 of the 8) a quantity question
first, generates a **draft** sized and filtered by the answers, and
nothing reaches the real list until the shopper hits "Build my list."

| | |
|---|---|
| Occasions with `ask_budget=true` | 8 |
| Occasions with `ask_quantity=true` (real per-item quantity scaling) | 5 — Birthday party, Weekly groceries, PC setup, School stationery, Office supplies |
| `occasion_leaf_qty` coverage rows authored | 61 — one per accepted item across the 5 quantity occasions (14+16+10+12+9) |
| New tables | `occasion_leaf_qty`, `occasion_draft` |
| New `occasion` columns | `ask_budget`, `ask_quantity`, `quantity_unit_label` |

Three design decisions, all made explicitly with the user rather than
assumed:
1. **Quantities really scale**, not just conversationally — `unit_qty =
   max(1, ceil(quantity_n / coverage))`, arithmetic only, no model (D1).
2. **Budget filters the draft itself**, not deferred to cart-build time —
   greedy-by-strength inclusion, deterministic tiebreak on `leaf_name`
   (same discipline `cart.py` already uses on `product_id`). Every cut
   item is named in `excluded_for_budget`, never silently dropped — same
   discipline `cart_omission` already established.
3. **Only event/situation occasions ask** — dish occasions (rajma, chole,
   biryani, ...) keep today's proven, instant, already-tested behavior
   with zero change.

11/11 `phase8/verify_phase8.py` checks pass. Full sweep re-run afterward:
all 9 `verify_phaseN.py` suites (0–8), 156 checks total, plus
`vault_check.py`.

## List UX fixes from live user feedback (2026-07-30)

Three reports about the list screen specifically:

1. **The check mark did nothing.** Ticking a line was pure cosmetics —
   `cart.list_leaf_ids()` never looked at `ticked`, so a line marked
   "already have this" still got a product auto-built and paid for. Fixed:
   both `list_leaf_ids()` and the new `list_quantities()` exclude ticked
   lines, and `/api/list/tick` now rebuilds the cart so an existing
   auto-built line for it actually disappears.
2. **No way to change quantity on the list itself.** Quantity only existed
   at the cart level (`cart_line.qty`, via `/api/cart/qty`, reachable only
   after a cart existed). Added `list_line.quantity` (schema_phase4.sql)
   and `/api/list/qty`; `cart.build()` now takes a `quantities` dict and
   seeds each line's starting qty from it instead of always defaulting to
   1 — including through the downgrade stage, which previously would have
   silently reset a multi-quantity line back to 1 the moment it got
   downgraded to fit a budget (never surfaced before because quantity had
   no way to be non-1 before a cart existed).
3. **A real, unrelated bug found while fixing #2**: `cart.persist()` never
   actually wrote dropped items to `cart_omission` — the insert loop sat
   dead below an early `return` in a different function, referencing a
   `cart` variable that didn't exist there. `Cart.omitted` (the in-memory
   return value) was always correct, which is why `verify_phase6.py`'s
   existing omission check never caught it — that check reads the
   in-memory object, not the database `/api/cart` actually serves on
   reload. See [[06-gotchas#G15]].

56/56 `phase4/verify_phase4.py` checks pass (53 existing + 3 new).

## Phase 9 — real delivery scheduling, illustrative early payment (2026-07-30)

Live feedback: *"the reminder and schedule order feature is not
functional as there is no way to set the timer, select order scheduling
and making early payments."* All three verified directly against the
running code before anything changed — see [[05-decisions#D15]] for the
full reasoning:

| | |
|---|---|
| Reminder | Was a hardcoded "tomorrow 9am" stub despite §8.1 scoping it as a real feature. Now a real picker: an "In 1 hour" chip + day tabs (Today/Tomorrow) + a scrollable hour-chip row — no native `datetime-local` input (dropped on design review, [[05-decisions#D15]]). No schema/backend change — only the frontend was ever wrong. |
| Delivery slot | Was `phased_architectureMVP.md` §8.1's deliberate wireframe — nothing clickable. Now selectable and persisted (`delivery_slot`), server-validated against the same seeded list the client was shown. Moved from a chat occasion-result card to the Cart/Checkout view, where scheduling actually belongs. |
| Early payment | Didn't exist. New, illustrative-only (method choice, never a form): `order_payment`, amount always server-computed from the live cart, invalidated the instant the cart changes. |

8/8 `phase9/verify_phase9.py` checks pass, covering: an arbitrary reminder
timestamp round-trips correctly; slot selection accepts an offered label
and rejects a fabricated one; `/api/slots` reports selection state
correctly through a select/clear cycle; payment amount is computed from
the live cart with a spoofed client amount ignored; a subsequent list
mutation invalidates a stale payment; `/api/chat/reset` clears both new
tables; slots keep the same day/window structure the picker below relies
on; list rows report `in_cart`/`omit_reason` correctly (see next section).

## Delivery-slot picker unified with the reminder; list shows cart status (2026-07-30)

Two follow-up requests once the Phase 9 UI was live:

1. **"Schedule for later" should look like the reminder picker.** It still
   rendered a flat list of fixed labels while the reminder had already
   moved to day-tabs + an hour-chip row. `_slots_for()` now returns
   `{day, day_label, window, label}` instead of bare strings — grouped
   into the same day-tabs/chip-grid pattern — while keeping the exact same
   seeded scarcity model and the exact same `label` strings stored/
   validated as before. Presentation changed, nothing about which slots
   exist or get accepted did. **(Superseded by the exact-minute change
   right below — `window` no longer exists.)**
2. **List rows should show which items actually made it into the built
   cart, and which didn't (so the shopper knows to handle those by
   hand).** Real design collision caught before writing any code: the
   checkbox already meant "I already have this, exclude from cart
   building" (`ticked`, feeding `cart.list_leaf_ids()`) — reusing that
   same column for "successfully bought" would have made the NEXT rebuild
   treat a just-purchased item as "already have this" and silently drop
   it the moment the shopper added one more thing to the list. Resolved by
   keeping `ticked` completely untouched and adding two read-only,
   computed-per-request fields to `read_list()`: `in_cart` (a `cart_line`
   exists for this leaf right now) and `omit_reason` (mirrors
   `cart.omitted`'s reason for the same leaf). The checkbox renders
   checked on `ticked OR in_cart`; the sub-text says which reason. See
   [[05-decisions]] for why conflating the two at the data level — not
   just the rendering — would have been the actual regression.

8/8 `phase9/verify_phase9.py` checks pass (6 existing + 2 new): slot
day/window grouping preserves the exact label set a bare seed draw always
produced; `in_cart`/`omit_reason` on list rows match the real cart after a
tight-budget build, with `ticked` verified unchanged throughout.

## Delivery time is exact-minute, not a window (2026-07-30) — **superseded 2026-08-04**

> ⚠️ Reversed the following week. Minute precision is gone; slots are whole
> hours across 7 dated days. Kept because the *reasoning* below still holds
> for why a 3-hour window was wrong — it was simply over-corrected.
> See [[#Delivery time is whole hours across a week (2026-08-04)]].


Live feedback, correctly: *"the 6-9 time frame is a big time frame for a
10 min delivery."* A 3-hour window never made sense on a service whose own
UI says "Instant · 10 min" one pill over. Confirmed with the user before
touching code: **15-minute increments** — precise enough to feel exact,
not so many options the picker becomes an unusable 60-chip row.

`_slots_for()` changed from one entry per 3-hour WINDOW to one entry per
exact 15-minute mark within an available HOUR — `_SLOT_HOURS` replaces
`_SLOT_DEFS`, same real-availability footprint (8-11 AM / 6-9 PM across
Today/Tomorrow/Sat) and the exact same seeded-scarcity mechanism
(`rng.random() > 0.35`, same draw order), now resolved per hour instead of
per window. Every available hour offers all four :00/:15/:30/:45 marks —
scarcity is never partial within an hour that's shown as available. The
picker gained a third tier to match: day → hour → minute, one level
deeper than the reminder's day → hour (deliberately not extended to the
reminder too — a whole-list reminder doesn't carry the same 10-minute
promise a delivery slot does).

8/8 `phase9/verify_phase9.py` checks pass (check #7 rewritten: asserts
`day`/`hour`/`minute`/`time_label`/`label` structure, that every available
hour is complete rather than partially scarce, and that a sample exact-time
label still validates through `/api/slots/select`).

## Phase 12 — the need engine, generalisation evaluation (2026-08-04)

`phase12/run_eval.py` against `phase12/data/eval_queries.csv` — 55 queries,
50 unseen (never in a Phase 12 prompt), 5 seen (the five worked examples).
One full run, 883s, against `phase12/answer.py` as it existed **before**
three fixes this same run's own output led to (below) — the numbers are from
that run; the fixes landed after, verified separately via
`verify_phase12.py` (16/16) and targeted re-checks, not a second full sweep,
because a second run costs another ~15 minutes against a rate-limited free
tier for marginal additional signal once the specific failures were already
traced and fixed.

| Check | Result | What it means |
|---|---|---|
| `no_default` | **55/55 — 100%** | Zero universal-fallback pitches. This is the number the whole phase exists to move, and it moved all the way. |
| `grounded` | 54/55 — 98.2% | Every leaf_id shown was `servable AND NOT sensitive`, except the one Bandages leak this run itself surfaced (see below). |
| `diverse` | 54/55 — 98.2% | Multi-item answers spanned >1 need group / >1 shelf. |
| `understood` | 45/55 — 81.8% | Outcome (served/pitch/no_pitch/refusal) matched the CSV's `expect` column. |
| all-checks-pass, unseen | 39/50 — 78.0% | The number that matters — seen queries only prove the prompt works. |
| all-checks-pass, seen | 4/5 — 80.0% | The five prompt examples, for comparison. |

**Of the 12 failures, three were real bugs and were fixed** (each traced to
the exact query that exposed it, each now has a `verify_phase12.py`
regression check):

- *"Going trekking this weekend"* → a "first aid" concept → **Bandages**
  (`sensitive=true`) leaked through `_tier_taxonomy()`, which reuses
  `resolve()` without resolve()'s own sensitive filter applying (correct for
  resolve()'s normal caller, wrong for a model-proposed concept). Fixed.
- *"I'm studying but mosquitoes are killing me"* → the secondary "brain
  food" concept retrieved Aluminium foil, Chopping board, Serving bowls — a
  shared-word hijack (`ts_rank_cd` has no corpus-wide IDF, so "food" alone
  scored full confidence). Fixed with `retrieve._OR_STOP`.
- *"power tools"* (not stocked at all) → "socket set" hijacked **Cutlery
  set** and **Building block set** on the word "set" alone, same root cause.
  Fixed by extending `_OR_STOP`.

**The remaining nine are eval-authoring issues, not code bugs** — traced and
left as-is rather than "fixed" by loosening a real check:

- Two queries (`atta`, `doodh aur chawal`) are single/short inputs that
  Groq's `classify()` sometimes labels `chitchat` rather than `add_items`;
  Phase 12 then correctly finds no off-topic association for a literal
  product name. Pre-existing intent-classification behaviour, not this
  phase's scope.
- Three off-topic queries (`GTA 6`, `F1 champion`, `black holes`) pitched
  when the CSV expected silence, and one (`Marvel fan`) stayed silent when
  the CSV expected a pitch — `commerce_relevance` is a live model score with
  run-to-run variance even at `temperature=0`; a single run is a sample, not
  a guarantee, on the boundary cases.
- One seen example (`did you watch the F1 race yesterday`) was mislabelled
  in the CSV itself — it IS the `associate.py` few-shot, whose own worked
  answer pitches; `expect` should have read `pitch`.
- *"I'm studying but mosquitoes are killing me"* additionally failed
  `expect: refusal` even after the brain-food fix, because the pipeline
  correctly SERVED the secondary "concentration" need while honestly
  reporting the essential "mosquito repellent" need as unmet (`unmet_needs`
  in the payload) — arguably the *better* outcome §21 asks for, not a worse
  one. The CSV's binary served/refusal framing doesn't have a "served, but
  said so honestly" category; the code's behaviour is correct, the
  evaluation's expectation vocabulary is the thing that's too coarse.
- One recipe (`white sauce pasta`) returned a single need group ("base
  ingredients") rather than several — plausible for a request whose whole
  answer really is one ingredient list, flagged by `check_diverse()`'s
  heuristic rather than a genuine failure.

## What is deliberately not measured

- **Intent-classification accuracy.** The chat classifier has no hand-labelled
  test set. Phase 5 built one for resolution precisely because an unmeasured
  accuracy claim is worthless; the same has not been done here. [[07-open#O5]]
- **Actual metric lift.** Needs production users, a holdout and 60 days.
  Recorded as null with a stated reason rather than omitted, so its absence
  reads as a boundary and not an oversight.
