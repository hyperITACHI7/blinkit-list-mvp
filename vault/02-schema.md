---
type: reference
answers:
  - what columns does table X have
  - what values does this CHECK constraint allow
  - which table holds Y
  - how many rows are in each table
verified_by: vault_check.py
updated: 2026-07-31
---

# 02 · Schema

All in schema `mvp` unless stated. **The corpus (`public.raw_mentions`) is in
`public`, not `mvp`.**

Three columns I guessed wrong last session and wasted calls on — the real
names are below: there is **no `l1_name`** (it is `l1`), `persona_history`
**does** have `bought_at` now (Phase 5 added it), and `product.rating` exists
only since Phase 6.

## Core taxonomy

### `leaf` — 264 rows, the Level-3 categories
```
leaf_id  int PK          l1  text            l2  text
leaf_name  text          synonyms  text[]    consideration_cost  smallint (1-5)
sensitive  bool          ubiquitous  bool    servable  bool
typical_price_band_paise  int4range         taxonomy_version  text
source  text             source_url  text    captured_at  timestamptz
```
- `source` ∈ `off | category_page | llm_gapfill | manual`
- **`l1` and `l2`, not `l1_name`.**
- `synonyms` is a Postgres array — the primary Hinglish path. See [[05-decisions#D2]].

### `leaf_embedding` — 264 rows (one per leaf; the TIER is disabled, the table is not)
```
leaf_id int PK   vec vector(384)   model text   taxonomy_version text   embedded_at timestamptz
```
Populated but **not used at request time** — the embedding tier is off.
See [[05-decisions#D3]].

### `product` — 796 rows (13 real, 783 synthetic)
```
product_id int PK   leaf_id int FK   name text   brand text   quantity text
price_paise int     image_ref text   provenance text        price_provenance text
source_url text     captured_at timestamptz
rating numeric(2,1) rating_count int  rating_provenance text
```
- `provenance` ∈ `REAL_OFF | SYNTHETIC_LLM`
- `price_provenance` ∈ `REAL | SYNTHETIC`
- `rating_provenance` ∈ `REAL | SYNTHETIC`  (**every row is SYNTHETIC**)
- `rating` between 1.0 and 5.0, or NULL
- `mrp_paise` — the struck-through list price. Invented like `price_paise`,
  and it inherits `price_provenance` rather than getting a fourth column: a
  made-up discount off a made-up price is **one** fabrication, not two.
  ~⅓ of products are NULL (no discount).
- **Three independent provenance axes on purpose.** A real product with an
  invented price and an invented rating must not render one badge implying all
  three. See [[05-decisions#D6]].
- Prices are integer **paise**, never floats.

## Occasion knowledge (Phase 2)

### `occasion` — 42 rows (30 servable)
```
occasion_id int PK   phrase text   canonical_name text   kind text
aliases text[]       sensitive bool   servable bool
taxonomy_version text   embedding vector(384)   created_at timestamptz
ask_budget bool (default false)      ask_quantity bool (default false)
quantity_unit_label text (nullable)
```
- `kind` ∈ `dish | event | situation`
- `ask_budget`/`ask_quantity`/`quantity_unit_label` — Phase 8. Authored
  `true` for exactly the 8 currently-servable event/situation occasions
  (`phase8/data/occasion_clarify_config.csv`); every dish and every other
  event/situation defaults `false` and keeps the pre-Phase-8 instant
  auto-add behavior unchanged.

### `occasion_source_vote` — 592 rows
```
occasion_id int   leaf_id int   source text   confidence real
raw_text text     match_kind text   voted_at timestamptz
```
- `source` ∈ `S1_recipe | S2_llm | S3_embed | S4_corpus | S5_authored`
- `match_kind` ∈ `exact | synonym | trigram | embedding`

### `occasion_leaf` — 505 rows, the accepted knowledge
```
occasion_id int   leaf_id int   strength real (0-1)   n_sources smallint
n_effective smallint   status text   reason text   decided_at timestamptz
```
- `status` ∈ `auto_accept | human_confirmed | review | rejected`
- **Only `auto_accept` and `human_confirmed` are read by the engine.**
  251 rows sit in `review` and are inert. See [[07-open#O1]].
- `n_effective` ≠ `n_sources`: correlated sources collapse to one.
  See [[05-decisions#D4]].

### `occasion_core_item` — 102 rows
The hand-written recall bar, authored *before* the pipeline ran so it cannot be
tuned to flatter the result.

## Engine + surfaces (Phase 3–4)

### `list_line` — the artifact everything attaches to
```
line_id int PK   user_id text   leaf_id int (nullable)   raw_text text
source text      ticked bool    quantity int
remind_at timestamptz    added_at timestamptz
```
- `source` ∈ `typed | occasion | suggestion | starter | widget | chat`
- **`schema_phase4.sql` is the sole owner of this CHECK.** Phase 6 must not
  redefine it — that caused a boot failure. See [[06-gotchas#G6]].
- `leaf_id` NULL means the text did not resolve and was kept verbatim.
- `ticked` is not decoration (live feedback, 2026-07-30): it means "I
  already have this / it's covered elsewhere." `cart.list_leaf_ids()` and
  `cart.list_quantities()` both exclude ticked lines, so the auto-builder
  spends no budget on one — same exclusion mechanism already used for a
  hand-picked (`user_picked`) product, just triggered by the checkbox too
  now instead of only by `/api/cart/pick`.
- `quantity` (added 2026-07-30, defaults to 1, `CHECK (quantity > 0)`)
  feeds `cart.build()`'s starting per-line qty via `list_quantities()` —
  multiple list lines for the same leaf sum rather than one silently
  winning. `/api/list/qty` is the only writer; clamps to `[1, 99]` rather
  than ever deleting a line.

### `suggestion_log` — 56 rows
```
suggestion_id int PK   user_id text   leaf_id int   parent_l1 text  parent_l2 text
occasion_id int        same_l1 bool   same_l2 bool  score real
reason_code text       shown_at timestamptz   accepted bool
```
Drives the breadth quota and the adjacency metric.

### `nudge_copy` — 138 rows, the suggestion-copy cache
```
leaf_id int   reason_code text   leaf_name_hash text   copy_text text
source text   generated_at timestamptz
```
- `source` ∈ `groq | template`
- **CHECK `copy_no_digits`: `copy_text !~ '[0-9]'`** — a structural bar on
  invented prices, enforced in the database so bypassing the code cannot
  defeat it.
- Keyed on `leaf_name_hash` so a rename invalidates stale copy.

### `abstention_log` (106) · `unserved_log` (43)
Why the engine stayed silent; what vocabulary it lacked.

### `persona` (7) · `persona_history` (45)
```
persona:         user_id text PK   name text   description text   adversarial bool
persona_history: user_id text      leaf_id int   bought_at timestamptz
```
- 3 of 7 personas are **adversarial** and shown as such in the UI.
- `bought_at` was added by Phase 5 with synthetic values across 90 days.
  See [[05-decisions#D8]].

## Instrumentation (Phase 5)

### `resolution_eval` — 604 rows, per-string results
```
run_id text   input_text text   sample text   input_class text   gold_kind text
gold_leaf_id int   got_leaf_id int   got_match_kind text   got_confidence real
correct bool   error_kind text
```
- `sample` ∈ `real | synthetic` — **never merged**
- `gold_kind` ∈ `in_taxonomy | out_of_taxonomy | not_a_product`
- `error_kind` ∈ `ok | wrong_leaf | missed | false_positive`

### `metric_run` — 37 rows, the headline numbers
```
run_id text   metric text   value double   unit text   claim_strength text
n int   detail text   taxonomy_version text   measured_at timestamptz
```
- `claim_strength` ∈ `measured | measured_synth | upper_bound | mechanism_only | not_measurable`
- **This column is the point.** See [[04-numbers]].

## Chat + cart (Phase 6)

### `chat_turn`
```
turn_id int PK   user_id text   role text   text text   intent text
intent_src text  payload jsonb   created_at timestamptz
```
- `role` ∈ `user | assistant`; `intent_src` ∈ `groq | deterministic`

### `cart_line`
```
cart_line_id int PK   user_id text   leaf_id int   product_id int
price_paise int       qty int        rating numeric
reason text           built_at timestamptz
```
- `reason` ∈ `top_rated | downgraded_for_budget | user_picked`
- `qty >= 1`; line total is `price_paise * qty`
- `UNIQUE (user_id, leaf_id)` — one product per category
- ⚠️ **`user_picked` rows survive a rebuild.** `cart.persist()` deletes
  `WHERE reason <> 'user_picked'`. Without that clause every rebuild would
  erase hand-picked products — and because picking also removes the item from
  the list, the rebuild would not put them back.

### `list_reminder`
```
user_id text PK   remind_at timestamptz   label text   created_at timestamptz
```
A reminder for the **whole list**. `list_line.remind_at` is per-item and still
exists for the widget, but the list surface no longer offers it. `when`
accepted any ISO timestamp from day one — Phase 9 only changed the
*frontend*, which used to hardcode "tomorrow 9am" on every tap. See
[[05-decisions#D15]].

### `cart_omission`
```
user_id text   leaf_id int   reason text   built_at timestamptz
```
- `reason` ∈ `over_budget | no_products`; PK `(user_id, leaf_id)`
- Nothing is dropped silently — every omission is surfaced.

### `cart_state`
```
user_id text PK   budget_paise int   built_at timestamptz
```
Exists so a rebuild keeps the budget the shopper set. See [[06-gotchas#G5]].

## Phase 7 — audit-only, never read by the resolver or the engine

### `live_fallback_log`
```
log_id int PK   phrase text   raw_candidates text[]   resolved_leaf_ids int[]
n_proposed int   n_resolved int   created_at timestamptz
```
Every `phase7/live_suggest.py` attempt, whatever the outcome. `raw_candidates`
is what the model said, untrusted; `resolved_leaf_ids` is what survived the
same `resolve()` cascade every other input goes through. Written for later
human curation only — a phrase gets promoted into `phase2/data/event_lists.csv`
by a person, never automatically. See [[05-decisions#D14]].

### `pivot_log`
```
pivot_id int PK   user_id text   leaf_id int   l1 text
reason_code text   copy_source text   shown_at timestamptz
```
- `reason_code` ∈ `catalog_gap | seeded_evergreen` — which path in
  `phase7/pivot.py:pick_pivot()` fired
- `copy_source` ∈ `groq | template` — whether the pivot line survived
  validation or fell back

## Phase 8 — the clarify-then-draft occasion flow

### `occasion_leaf_qty`
```
occasion_id int   leaf_id int   coverage numeric (>0)
PK (occasion_id, leaf_id)
```
"One retail item covers `coverage` quantity-units" — e.g. one 2L Cola
covers 4 guests. Authored (`phase8/data/occasion_leaf_qty.csv`), same
epistemic status as `event_lists.csv` itself: a stated estimate, not a
measured one. `coverage = 999` means "effectively fixed" (one pack
regardless of the quantity-unit count — birthday candles, salt, dishwash
liquid). Only populated for the 5 occasions with `ask_quantity = true`
that actually have a per-head consumable; `build_draft()` defaults missing
rows to `coverage = 1` rather than crashing.

### `occasion_draft` — one active draft per user, singleton like `cart_state`
```
user_id text PK      occasion_id int FK   stage text
budget_paise int      quantity_n int
draft_items jsonb (default '[]')      excluded_for_budget jsonb (default '[]')
created_at timestamptz      updated_at timestamptz
```
- `stage` ∈ `awaiting_budget | awaiting_quantity | awaiting_selection`
- `draft_items`/`excluded_for_budget` hold serialized `DraftLine`s
  (`leaf_id, leaf_name, l1, l2, strength, unit_qty, unit_price_paise,
  line_total_paise`) — the SAME shape `build_draft()` returns, so the row
  can be re-rendered without recomputing anything.
- Nothing here is ever read by `cart.py` or `engine.assemble()` — a draft
  is invisible to the rest of the app until `/api/occasion/draft/commit`
  copies its `draft_items` into `list_line` and deletes the row.

## Phase 9 — real delivery scheduling, illustrative early payment

See [[05-decisions#D15]] for why "Schedule delivery" moved from a
deliberate wireframe to a real feature.

### `delivery_slot` — singleton per user, like `cart_state`
```
user_id text PK   label text   selected_at timestamptz
```
No row = instant / 10-minute delivery (today's default). `label` is
re-validated against the same seeded slot list on every write
(`phase4/app.py:_slots_for()`) — a selection can never be accepted for a
slot that wasn't actually offered.

### `order_payment` — singleton per user
```
user_id text PK   method text   amount_paise int   paid_at timestamptz
```
- `method` ∈ `upi | card | cod`
- `amount_paise` is **always computed server-side** from the live cart
  total at confirm time (`phase4/app.py:api_payment_confirm()`) — never
  accepted from the client, same discipline as every price decision
  elsewhere in this app.
- Illustrative only — no real payment gateway, no card/UPI-ID field
  anywhere in the frontend markup.
- Invalidated (row deleted) by any list or cart-line mutation:
  `cart.rebuild_if_exists()` (every list-level change) plus
  `/api/cart/qty` directly (the one cart-mutating route that bypasses
  `rebuild_if_exists()`) — a payment claim must not outlive the cart it
  was for, same principle as [[06-gotchas#G5]].

## Phase 10 — category browsing

### `category_alias` — 82 rows, the L1/L2 counterpart of `leaf.synonyms`
```
alias text PK    level text    cat_name text
```
- `level` ∈ `l1 | l2`; `cat_name` must equal an existing `leaf.l1` or
  `leaf.l2` value **exactly** — `phase10/load_categories.py` refuses to
  load a row that names a category the taxonomy doesn't have, so a typo
  fails at build time instead of silently never matching.
- GIN trigram index on `alias`, mirroring how leaf synonyms are searched in
  `build/resolve.py`'s tier 3. `phase10/category.py` reads it.
- Holds the words that resolve to no LEAF but do name a shelf: `crockery`,
  `garments`, `kapde`, `bartan`, `car accessories`, `college books`, and
  the misspellings no trigram floor can reach (`kichin`).
- 🚫 **Never patch this table directly** — the loader rebuilds it from
  `phase10/data/category_aliases.csv` and a live-only fix silently reverts
  ([[06-gotchas#G13]]).

## Phase 11 — items offered, not yet written

### `list_proposal` — singleton per user, like `cart_state`
```
user_id text PK   kind text   title text   items jsonb   created_at timestamptz
```
- `kind` ∈ `occasion | live_fallback | category`.
- `items` is `[{leaf_id, leaf_name, ...}]` — the set the shopper is being
  offered. **No row = nothing awaiting a decision.**
- Written by `chat.py` whenever a branch generates items; consumed by
  `POST /api/proposal/commit`, which writes only the ticked `leaf_ids`
  **intersected with this row** and then deletes it.
- Cleared by `/api/chat/reset` and by `clear_list`.

⚠️ **Not the same thing as `occasion_draft`, deliberately.** That table
holds a multi-turn wizard whose handler intercepts every following turn;
this one is inert and has no opinion about routing. See
[[05-decisions#D17]] for why merging them breaks "build my cart".

## Bookkeeping

### `phase_check` — 628 rows, **cumulative across all runs**
```
check_id int PK   phase text   check_name text   passed bool   detail text   ran_at timestamptz
```
⚠️ Do not read this as current pass/fail — it accumulates history, so an old
failure stays visible forever. For current status run the suites
([[01-runbook#Verify everything]]) or see [[04-numbers#Suite sizes]].

### `gate_run` — 4 rows, one per Phase 2 gate execution.
