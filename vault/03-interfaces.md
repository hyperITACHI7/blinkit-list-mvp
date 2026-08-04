---
type: reference
answers:
  - what is the signature of resolve / assemble / build / respond
  - what API routes exist
  - what does a module export
  - what shape does an endpoint return
verified_by: vault_check.py
updated: 2026-07-29
---

# 03 · Interfaces

Signatures only — the **why** is in [[05-decisions]].

## Import paths

Each phase's config puts sibling folders on `sys.path`. From inside a phase
folder you import flat: `from resolve import resolve`, `import engine`,
`import cart as cartlib`. There are no packages, no `__init__.py`, no relative
imports. `phase4/app.py` adds `build`, `phase2`, `phase3`, `phase6`.
`phase6/chat.py` additionally puts `phase7` on `sys.path` itself (Phase 7
sits ON TOP of Phase 6, the same relationship Phase 6 has to Phase 3 — wired
in at chat.py because that's the only place either capability is reachable
from).

## `build/config.py`
```python
SCHEMA = "mvp"; TAXONOMY_VERSION = "0.1.0"
EMBEDDING_MODEL = "all-MiniLM-L6-v2"; EMBEDDING_DIM = 384
GROQ_TEMPERATURE = 0.0
add_parent_to_path() -> None      # needed before importing phase0.llm.groq_client
```

## `build/db.py`
```python
get_conn() -> psycopg.Connection  # search_path = mvp, public; autocommit
schema_exists(conn) -> bool
table_names(conn) -> list[str]
record_check(conn, phase, name, passed, detail)   # writes phase_check
```

## `build/resolve.py` — the resolution cascade
```python
TRIGRAM_FLOOR = 0.42
EMBED_FLOOR   = 0.55
ENABLE_EMBEDDING_TIER = False     # OFF on evidence — see [[05-decisions#D3]]
GENERIC_TERMS: frozenset[str]     # category words that resolve to NOTHING

@dataclass
class Resolution:
    leaf_id: int | None
    leaf_name: str | None
    l1: str | None
    confidence: float
    match_kind: str    # exact | synonym | trigram | embedding | unresolved
    query: str
    @property resolved -> bool

normalise(text) -> str            # lowercase, strip punctuation, collapse space
fold(text) -> str                 # lossy transliteration fold, fuzzy tiers only
resolve(conn, text, embedder=None) -> Resolution
```

Tier order: `0 normalise → 0b generic guard → 1 exact → 2 synonym →
2b folded synonym → 3 trigram → 4 embedding (disabled) → unresolved`.

## `phase3/budget.py`
```python
@dataclass(frozen=True)
class Budget:
    rupees: int | None      # None = no budget stated
    raw: str | None
    ask: bool = False       # intent seen but unreadable → ASK, never infer
    @property paise -> int | None

parse_budget(text) -> Budget      # never guesses
strip_budget(text) -> str
```

## `phase3/engine.py`
```python
@dataclass class OccasionMatch: occasion_id, phrase, canonical_name, kind, servable, sensitive
@dataclass class ListItem:      leaf_id, leaf_name, l1, l2, strength, have, price_paise
@dataclass class Suggestion:    leaf_id, leaf_name, l1, l2, score, strength,
                                same_l1, same_l2, reason_code
                                # NOTE: no .copy — fetch via get_copy()
@dataclass class Assembly:      outcome, message, items, suggestion,
                                suggestion_blocked, budget, occasion, notes, total

## `phase3/engine.py`
```python
ENABLE_OCCASION_EMBEDDING_TIER = False  # OFF on evidence — see [[05-decisions#D13]]

@dataclass
class OccasionMatch:
    occasion_id: int; phrase: str; canonical_name: str; kind: str
    servable: bool; sensitive: bool
    ask_budget: bool; ask_quantity: bool; quantity_unit_label: str | None
    confidence: float
    match_kind: str    # exact | alias | embedding
    # NOTE: field order matters here — it matches the SQL SELECT column
    # order in resolve_occasion() exactly, because all three call sites
    # build one via OccasionMatch(*row, confidence=..., match_kind=...).

resolve_occasion(conn, text, embedder=None) -> OccasionMatch | None
detect_multi_intent(conn, text, embedder=None) -> list[OccasionMatch]
check_abstain(conn, user_id, occasion, basket_leaf_ids) -> str | None
occasion_items(conn, occasion_id, owned) -> list[ListItem]
find_gaps(conn, occasion_id, exclude) -> list[ListItem]
rank_suggestion(conn, user_id, gaps, owned_l1, owned_l2, headroom_paise)
    -> tuple[Suggestion | None, str | None]
log_suggestion(conn, user_id, occasion_id, s) -> None
user_history(conn, user_id) -> set[int]
assemble(conn, user_id, text, embedder=None, extra_list=None, commit=True) -> Assembly

# Phase 8 — clarify-then-draft. No model anywhere in this path (D1).
@dataclass class DraftLine: leaf_id, leaf_name, l1, l2, strength, unit_qty,
                            unit_price_paise, line_total_paise
@dataclass class Draft:     occasion, quantity_n, budget_paise,
                            items, excluded_for_budget
                            .total_paise

build_draft(conn, occ: OccasionMatch, quantity_n: int | None,
           budget_paise: int | None) -> Draft
    # unit_qty = max(1, ceil(quantity_n / coverage)) when occ.ask_quantity
    # and quantity_n given, else 1. Budget filter is greedy-by-strength
    # (strength DESC, leaf_name tiebreak) — cut items go to
    # excluded_for_budget, never silently dropped (D6).
```

`Assembly.outcome` ∈ `ok | unserved | unresolved | ask_budget`.
`suggestion_blocked` ∈ `no_gaps | nothing_affordable | breadth_quota |
sensitive_leaf_in_cart | sensitive_occasion`. **All nine render distinctly.**

## `phase3/copy_layer.py`
```python
get_copy(conn, leaf_id, leaf_name, reason_code) -> str   # cache read, never generates
validate(text, leaf_name) -> str | None                  # None = rejected
template_for(reason_code, leaf_name) -> str
name_hash(leaf_name) -> str
```

## `phase6/cart.py` — no model appears in this file
```python
@dataclass class CartLine: leaf_id, leaf_name, l1, product_id, product_name,
                           brand, quantity, price_paise, rating, rating_count,
                           provenance, price_provenance, reason
@dataclass class Cart:     lines, omitted, budget_paise
                           .total_paise .downgrades .within_budget

build(conn, leaf_ids: list[int], budget_paise: int | None,
     quantities: dict[int, int] | None = None) -> Cart
    # quantities: leaf_id -> starting qty (default 1). Preserved through
    # the downgrade stage explicitly -- CartLine's dataclass default would
    # otherwise silently reset a multi-quantity line back to 1 the moment
    # it gets downgraded to fit the budget.
persist(conn, user_id, cart) -> None
list_leaf_ids(conn, user_id) -> list[int]
    # excludes ticked lines too now (2026-07-30) -- ticked means "already
    # have this," not decoration.
list_quantities(conn, user_id) -> dict[int, int]
    # leaf_id -> summed quantity across every non-excluded list line.
rebuild_if_exists(conn, user_id) -> bool     # call after ANY list mutation
    # also clears order_payment (Phase 9) unconditionally, first thing --
    # a payment claim must not outlive the cart it was for.
remember_budget(conn, user_id, budget_paise) -> None
to_json(cart) -> dict
```

Choice rule: `rating DESC, price ASC, product_id ASC` — a **total** order, so
carts are reproducible. Budget fitting: downgrade to exhaustion, then drop.

## `phase6/chat.py`
```python
INTENTS = {add_items, remove_items, build_cart, occasion,
           show_list, clear_list, browse_category, chitchat}

classify(text, history=None) -> tuple[str, list[str], str]   # (intent, phrases, src)
classify_deterministic(text) -> tuple[str, list[str]]        # no model, full fallback
respond(conn, user_id, text, embedder=None) -> dict
    # -> {reply, intent, intent_src, payload}
history(conn, user_id, limit=40) -> list[dict]

_unknown_thing(conn, user_id, phrase, embedder) -> (reply, payload)
    # the shared "no idea what that is" path: live RAG fallback first,
    # deterministic honest refusal second. Surviving candidates are
    # PROPOSED, never written.
_browse_result(conn, user_id, cat) -> (reply, payload)
    # a resolved category as a short sentence + a proposal
```

⚠️ **`_unknown_thing()` lost its `add_to_list` argument in Phase 11.** It
existed so the occasion branch could auto-add while a browse only showed;
nothing auto-adds now, so the asymmetry has nothing left to express. Any
branch that generates items puts `payload["proposal"]` in its reply and
writes nothing — see [[05-decisions#D17]].

## `phase11/proposal.py` — items offered, not yet written
```python
store(conn, user_id, kind, items, title=None) -> list[dict]
    # replaces any pending proposal; drops items with no leaf_id
    # (nothing can be ticked onto a list that the taxonomy couldn't place)
get(conn, user_id)   -> {kind, title, items} | None
clear(conn, user_id) -> None
commit(conn, user_id, leaf_ids) -> list[dict] | None
    # leaf_ids=None commits all. Whatever is passed is INTERSECTED with the
    # stored proposal, so a client cannot commit a leaf never offered.
    # Returns None when there was no proposal (-> the route answers 400).
```
No state machine here on purpose: `phase8/draft.py` is the multi-turn
wizard and it intercepts every following turn; a proposal must not.

`browse_category` (Phase 10) is the branch a category name lands in. Two
routing subtleties worth knowing before editing `respond()`:

- **`_ASK_CATALOG_RE` is checked BEFORE intent dispatch.** "what do you
  sell" also matches the browse pattern, and the meta-question is the more
  specific reading — it gets the factual L1 list, not one shelf.
- **A bare category name has no keyword** for the deterministic classifier
  to catch, so "crockery" falls through to `add_items`. When nothing
  resolves as an item, `respond()` then asks `resolve_category()` and
  promotes the turn to `browse_category` if the taxonomy recognises it.
  The promotion is decided by the taxonomy, never guessed from word shape.

## `phase7/live_suggest.py` — the live "RAG" fallback (Part A)
```python
LIVE_SYSTEM: str            # no leaf_id anywhere in it — see [[05-decisions#D1]]

@dataclass class LiveItem:     leaf_id, leaf_name, l1, l2, raw_term
@dataclass class LiveFallback: phrase, items: list[LiveItem], badge="ai_suggested_unverified"

suggest_candidates(client, phrase) -> list[str]     # ONE raw Groq call, untrusted output
live_occasion_fallback(conn, phrase, embedder=None) -> LiveFallback | None
    # every candidate re-validated through build/resolve.py's resolve();
    # unresolved candidates are dropped, never shown. Logs every attempt to
    # live_fallback_log regardless of outcome.
```

⚠️ **Two things changed here in Phase 10** ([[05-decisions#D16]]):

1. **Reach widened.** It is no longer called only from the occasion branch.
   Every "no idea what that is" branch reaches it via `chat._unknown_thing`.
   Before this it almost never ran, because nothing a shopper typed about a
   CATEGORY ever classified as an occasion.
2. **Acceptance tightened.** A candidate must resolve `exact` or `synonym`
   — a `trigram` near-miss is now discarded. Elsewhere `resolve()` is fed
   something a human typed, so fuzzy is typo correction; here the input is a
   term the MODEL invented, possibly for a domain we don't stock, and
   trigram will happily turn "dumbbell" into a plate. Measured live before
   the fix: "gym equipment" was answered with *Dinner plates, Notebook*.

## `phase10/category.py` — resolve text to a CATEGORY, not a leaf
```python
@dataclass class CategoryMatch:
    level        # "l1" | "l2"
    name, match_kind ("exact"|"alias"|"trigram"), confidence
    leaf_names: list[str], leaf_ids: list[int]
    parent_l1    # set for l2 matches only
    .is_empty    # category exists but stocks nothing — a stock fact, not a miss

resolve_category(conn, text) -> CategoryMatch | None
    # exact (L1/L2 name) -> alias (category_alias) -> folded alias -> trigram.
    # L2 is tried before L1 at every tier: "kitchen" should land on the
    # specific shelf, not the whole of Household essentials.

nearest_categories(conn, text, limit=2) -> list[str]
    # "closest shelf" hint for an honest refusal. FLOORED, and returns []
    # when nothing is close — an unfloored ranking always returns its top
    # row, which answered "power tools" with "Personal care".
```

## `phase10/load_categories.py` — build step, not a runtime path
```python
read_rows(path) -> list[dict]   # strips '#' comment lines before DictReader
main() -> int                   # refuses aliases naming an unknown category
```
Rebuilds `category_alias` from `phase10/data/category_aliases.csv`. Per
[[06-gotchas#G13]], never patch that table directly — it is regenerated
from the CSV and a live-only fix silently reverts.

## `phase7/pivot.py` — the playful sales-pivot persona (Part B)
```python
PIVOT_SYSTEM: str           # no leaf_id anywhere in it
PIVOT_TEMPLATES: dict[str, str]   # keyed by reason_code, the always-safe fallback

@dataclass
class PivotChoice:
    leaf_id: int; leaf_name: str; l1: str; l2: str
    reason_code: str    # catalog_gap | seeded_evergreen

pick_pivot(conn, user_id, text="", allow_blind=True) -> PivotChoice | None
    # deterministic, no model. Tiers: greeting-mismatch -> _topic_pick ->
    # [catalog_gap -> seeded_evergreen].
    # ⚠️ allow_blind=False stops after _topic_pick — the two tiers that
    # actually READ the message — and returns None instead of falling
    # through to the last two, which never have. chat.py ALWAYS calls it
    # that way; the blind tiers are the ball-pen bug. See [[05-decisions#D20]].
validate_pivot(text, leaf_name) -> str | None
    # rejects: empty/too long, ANY digit (structurally blocks a fabricated
    # date, same mechanism as copy_layer's price guard), leaf_name absent
phrase_pivot(client, text, pivot) -> str | None    # ONE bounded Groq call
phrase_pivot_safe(text, pivot) -> tuple[str, str]  # (line, "groq"|"template")
```

## Phase 12 — the need engine

The stage that turns a SITUATION into products. See [[05-decisions#D20]].
Reached from exactly two places in `chat.py`: `_unknown_thing()` and the
chitchat branch. Both are additive — if Phase 12 returns `None`, the
pre-Phase-12 behaviour runs unchanged.

### `phase12/needs.py` — situation to needs (the only model call here)
```python
INTENT_TYPES: set[str]   # product_search occasion_planning problem_solving
                         # recipe trip setup gifting browse off_topic
PRIORITIES = ("essential", "useful", "optional")

@dataclass
class NeedGroup:
    need: str; priority: str; search_concepts: list[str]

@dataclass
class NeedPlan:
    query: str; intent_type: str; context: dict
    commerce_relevance: float          # 0.0-1.0, model-scored
    need_groups: list[NeedGroup]
    source: str                        # groq | deterministic | none
    ms: int
    is_empty -> bool; all_concepts -> list[str]; as_dict() -> dict

build_plan(query, history=None, catalogue_hint="") -> NeedPlan
    # ONE bounded Groq call. NEVER raises — any failure returns
    # deterministic_plan(), which treats the message as one search concept.
parse_plan(query, content) -> NeedPlan | None   # validate-only, no I/O
deterministic_plan(query) -> NeedPlan
```
⚠️ `parse_plan` **re-sorts** need groups essential-first. The model's ordering
is not trusted, because that ordering decides who gets the last slots under
`RETRIEVE_TOTAL_CAP`.

### `phase12/retrieve.py` — concepts to leaves (NO model in this file)
```python
PRIORITY_WEIGHT = {"essential": 1.00, "useful": 0.94, "optional": 0.88}

@dataclass
class Hit:      leaf_id, leaf_name, l1, l2, score, tier, concept
@dataclass
class GroupResult:  need, priority, hits: list[Hit]
@dataclass
class Retrieval:    groups, trace;  leaf_ids -> list[int]; is_empty -> bool

catalogue_hint(conn, limit=20) -> str      # compact L1 list for the prompt
search_concept(conn, concept, allow_broadening=True) -> (list[Hit], dict)
retrieve_for_plan(conn, plan) -> Retrieval
```
Tiers, best-wins per leaf:
`exact 1.00 > synonym 0.95 > enrich_alias 0.80 > enrich_fts 0.68 >
enrich_trigram 0.60 > broadened 0.55`, each scaled by
`QUALITY_FLOOR + (1-QUALITY_FLOOR) * quality`, then dropped below
`KEEP_FLOOR`. Numbers in [[04-numbers#Phase 12]].

⚠️ **Empty is a valid result.** There is no default product anywhere in this
file, and `KEEP_FLOOR` is what makes returning nothing reachable.

### `phase12/associate.py` — off-topic topic to commerce, dynamically
```python
@dataclass
class Association:
    theme: str; entities: list[str]
    is_situation: bool                 # THE ROUTER — not commerce_relevance
    commerce_relevance: float; concepts: list[str]
    hits: list[Hit]; band: str         # high | medium | low
    best -> Hit | None

associate(conn, text) -> Association | None
should_pitch(assoc) -> bool            # band in (high, medium) AND hits
```
⚠️ Entity matches are ranked ABOVE concept matches at `medium` band only.
At `high` the shopper is already shopping and the concepts are the answer.

### `phase12/answer.py` — composing the reply
```python
answer_situation(conn, user_id, text, history=None, plan=None)
    -> (reply, payload) | None     # payload["outcome"] == "need_plan"
answer_offtopic(conn, user_id, text, history=None)
    -> (reply, payload) | None     # "commerce_association", or routes to
                                   # answer_situation when is_situation
log_plan(conn, user_id, plan, result, outcome)   # never raises
```

### `phase12/jsonsafe.py`
```python
loads(content) -> dict | None   # strips fences, removes trailing commas,
                                # closes truncated brackets. Returns dicts
                                # only — a list or scalar is a misread.
```

### Build steps (not runtime paths)
```bash
python phase12/apply_schema.py          # leaf_enrichment + need_plan_log
python phase12/enrich_leaves.py         # idempotent; skips unchanged leaves
python phase12/enrich_leaves.py --offline   # deterministic, no Groq
python phase12/enrich_leaves.py --force     # re-derive everything
python phase12/run_eval.py              # the 55-query generalisation test
python phase12/demo.py "<query>"        # print every pipeline stage
```

## `phase8/draft.py` — the clarify-then-draft wizard's state machine
```python
get_draft(conn, user_id) -> dict | None
    # {occasion_id, stage, budget_paise, quantity_n, draft_items,
    #  excluded_for_budget}; stage in awaiting_budget | awaiting_quantity |
    #  awaiting_selection

start_draft(conn, user_id, occ: OccasionMatch,
           initial_budget_paise: int | None = None) -> dict
    # called from chat.py's occasion branch ONLY when a.occasion.ask_budget.
    # `initial_budget_paise` skips the budget question when the SAME
    # message that resolved the occasion already stated one.
handle_draft_turn(conn, user_id, text, embedder=None) -> dict | None
    # the ONE entry point chat.py calls, before its own classify()-based
    # routing. None means "nothing pending" or "just abandoned" -- both
    # fall through to normal handling. A dict means the wizard owns this
    # turn; every dict has the same shape as chat.respond()'s return value.
```
Every stage (including `awaiting_selection`, once a draft is fully
rendered) shares one escape hatch: an unambiguous "clear my list" abandons
the draft (row deleted) rather than trapping the shopper in it.
`awaiting_budget`/`awaiting_quantity` additionally abandon on a different,
confidently-resolved occasion. `excluded_for_budget` is never a silent
drop — same naming discipline `cart_omission` already established — every
cut item is named, not hidden. Nothing reaches `list_line` until
`/api/occasion/draft/commit` fires.

## Groq client (parent project)
```python
config.add_parent_to_path()
from phase0.llm.groq_client import GroqClient, QuotaExhausted
GroqClient().chat(messages, max_tokens=256, temperature=None) -> tuple[str, dict]
MODEL = "llama-3.1-8b-instant"
```
Always pass `temperature=config.GROQ_TEMPERATURE`.

## HTTP API — `phase4/app.py`, port 8700

| Method | Route | Notes |
|---|---|---|
| GET | `/` | the shell |
| GET | `/api/bootstrap` | personas, starters, ghost examples, catalogue stats |
| GET | `/api/list?user_id=` | list lines |
| POST | `/api/list/add` | `{user_id, text, source}` → also rebuilds the cart |
| POST | `/api/list/edit` | `{user_id, line_id, text}` — rewrites a line and **re-resolves** it; empty `text` deletes it |
| POST | `/api/list/remove` | `{user_id, line_id}` — **line_id, not text** |
| POST | `/api/list/tick` | `{user_id, line_id}` — "already have this," excludes it from the next cart build |
| POST | `/api/list/qty` | `{user_id, line_id, qty}` — clamped `[1,99]`; feeds `cart.build()`'s starting qty for that leaf |
| POST | `/api/list/remind` | `{user_id, line_id}` |
| POST | `/api/assemble` | `{user_id, text}` → `Assembly` as JSON |
| POST | `/api/suggestion/accept` | `{user_id, leaf_id}` — opt-in |
| POST | `/api/chat` | **the chat surface.** `{user_id, text}` → `{reply, intent, intent_src, payload, lines, cart}` |
| GET | `/api/chat/history` | `?user_id=` — stored transcript |
| POST | `/api/chat/reset` | clears chat, cart, list for that user |
| GET | `/api/cart` | `?user_id=` — persisted cart or `null` |
| POST | `/api/cart/pick` | `{user_id, product_id, qty, line_id?}` — adds to cart as `user_picked` and **ticks** the list row (does not delete it). Pass `line_id` for an **unresolved** line (it has no `leaf_id` to match on) |
| GET | `/api/search` | `?q=&limit=` — free-text product search for lines the resolver refused. Does **not** resolve to a leaf first |
| GET | `/api/list/reminder` | `?user_id=` — the whole-list reminder |
| POST | `/api/list/reminder` | `{user_id, when, label}`; `when: null` clears |
| GET | `/api/leaf/<int:leaf_id>/products` | 3 products, for the suggestion tile |
| GET | `/api/leaf/<int:leaf_id>/browse` | `?limit=` — the whole shelf, best-rated first |
| POST | `/api/cart/qty` | `{user_id, leaf_id, qty}` — stepper; `0` removes. Marks the line `user_picked` |
| GET | `/api/storefront` | `?user_id=` — categories, frequently-bought, ETA, free-delivery threshold |
| GET | `/api/category/<path:l1>/leaves` | the browse screen's left rail (`path:` — L1 names contain `&` and spaces) |
| GET | `/api/slots?seed=&user_id=` | real, selectable delivery slots (Phase 9, was a wireframe — [[05-decisions#D15]]); each slot is `{day, day_label, hour, hour_label, minute, time_label, label}` where `day` is an ISO date and `minute` is always `0` — **whole hours only**, across the next 7 dated days, with today's already-passed hours omitted; `time_label` reads `"2 PM"`, `day_label` reads `"Today, 04 Aug"` / `"Thursday, 06 Aug"`; `label` is the one string stored and validated, e.g. `"Friday, 07 Aug - 5 PM"`; response includes `selected` and `remedy` |
| POST | `/api/slots/select` | `{user_id, label, seed?}` — `label: null` clears; a `label` must be one of `seed`'s currently offered slots or 400 |
| POST | `/api/payment/confirm` | `{user_id, method}` — `method` ∈ `upi\|card\|cod`; `amount_paise` is always computed server-side from the live cart, any client-sent amount is ignored |
| GET | `/api/debug/state` | unserved log, adjacency, abstentions |
| GET | `/api/occasion/draft` | `?user_id=` — pending clarify-then-draft wizard state, for re-hydrating after a page refresh |
| POST | `/api/occasion/draft/commit` | `{user_id, leaf_ids?}` — the ONLY place a draft ever reaches `list_line`; omit `leaf_ids` to commit everything currently in `draft_items` |
| GET | `/api/proposal` | `?user_id=` — pending tick list, for re-hydrating after a page refresh (Phase 11); `null` when nothing awaits a decision |
| POST | `/api/proposal/commit` | `{user_id, leaf_ids?}` — the ONLY place a proposal reaches `list_line`. `leaf_ids` is intersected with the stored proposal, so an id never offered cannot be written; 400 when no proposal is pending |
| GET | `/api/debug/need-plan` | `?user_id=&limit=` — Phase 12's `need_plan_log` trace (§27): intent, context, need groups, per-concept retrieval scores, final leaf ids. **404 unless `DEBUG_ROUTES=1`** in the environment — never set on the deployed service; this is a development instrument and the log holds raw model output |

`preflight()` runs on boot and applies Phase 4, Phase 6, Phase 7, Phase 8,
Phase 9, Phase 10, Phase 11 **and** Phase 12 schema.

`read_cart()` (`phase4/app.py`) carries two more keys since Phase 9:
`delivery` (`{label}` or `null`) and `payment` (`{method, amount, paid_at}`
or `null`) — both ride along on every `/api/cart` response and every
mutation response that already returns `cart`, same pattern `omitted`/
`bill` already established.

`read_list()` (`phase4/app.py`) carries two more keys, computed fresh on
every read from `cart_line`/`cart_omission` — never stored on `list_line`,
never read by `cart.list_leaf_ids()`'s exclusion logic:
- `in_cart` (bool) — a `cart_line` row exists for this leaf right now
- `omit_reason` (`over_budget | no_products | null`) — set when the
  builder tried this leaf and couldn't fit it, mirrors `cart.omitted`'s
  reason for the SAME leaf but surfaced per list-row instead of only in a
  cart-view summary banner

The frontend's checkbox renders checked when `ticked OR in_cart` — one
visual meaning ("this line is settled"), two different reasons in the
sub-text. `ticked` itself is completely unchanged.

## Frontend

`phase4/static/app.js` — `send()` posts to `/api/chat`; `addFromWidget()` posts
to `/api/list/add` and never touches `.is-active` (capture must not leave the
home screen). `phase4/static/design_tokens.css` holds every colour; `styles.css`
must contain **zero stray brand hex** — asserted by `verify_phase4.py`.
