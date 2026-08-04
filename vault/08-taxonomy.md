---
type: reference
answers:
  - what are the L1 categories
  - which leaves are sensitive
  - which occasions are servable
  - what words resolve to nothing
  - what can I safely type in a demo
verified_by: vault_check.py
updated: 2026-07-30
---

# 08 · Taxonomy

264 leaves across 18 L1 parents. Query-free reference so you don't hit the DB
for "what can I type".

## L1 parents

| L1 | Leaves |
|---|---|
| Grocery & staples | 39 |
| Fashion & accessories | 30 |
| Household essentials | 27 |
| Stationery & office | 20 |
| Electronics accessories | 18 |
| Dairy & breakfast | 16 |
| Snacks & munchies | 15 |
| Fruits & vegetables | 15 |
| Pop culture & fandom | 14 |
| Personal care | 13 |
| Automotive | 11 |
| Beverages | 9 |
| Sauces & condiments | 8 |
| Ready to eat | 7 |
| Pharmacy & wellness | 7 |
| Beauty & cosmetics | 6 |
| Baby care | 5 |
| Pet care | 4 |

**Pop culture & fandom** is from Phase 7 §Part C — merch, not groceries.
Leaf/L2 names are franchise-neutral by design (`Superhero action figure`,
not `Spider-Man action figure`); franchise/character terms
(spiderman, marvel, batman, naruto, funko, lego, ...) live only in
`synonyms`, the same mechanism that already lets `atta` resolve via
`wheat flour`. Synthetic product names are additionally checked against a
franchise-term deny-list (`build/gen_synthetic_products.py`) so a generated
listing can never claim real licensing. See [[05-decisions#D14]].

**Electronics accessories, Stationery & office, and Fashion & accessories**
were expanded/added 2026-07-30 — the "workstation/office domain" gap
explicitly logged and deferred earlier (`vault/07-open.md`, `TODO.md` §1C)
is now closed. Grounded against Blinkit's live category page rather than
guessed: Blinkit sells a full Electronics category (Mobile & Computer,
Chargers & Cables, Smart Watches) and a Stationery & Games category.
Electronics accessories' 13 new leaves (`Computers & laptops`,
`Computer peripherals`, `Wearables` L2s) sit under the **existing** L1
rather than a rename, since that L1 name is load-bearing in
`gen_synthetic_products.py`'s `SIZES` dict.

⚠️ **This file previously recorded that apparel was deliberately excluded**
because Blinkit's "fashion" is only Jewellery / Innerwear / Bags, and that
inventing a clothing catalog would misrepresent what a real Blinkit-style
app stocks. **That call was reversed on 2026-07-31 by explicit user
instruction — see [[05-decisions#D16]].** The MVP's catalog is now allowed
to exceed Blinkit's real one, and the leaf list should not be read as a
claim about Blinkit's actual inventory. The 47 leaves added that day
(`Men's clothing` 9, `Women's clothing` 9, `Kitchenware & crockery` 12,
`Books & reading` 6, and a new `Automotive` L1 with 11) are **authored
from general knowledge of Indian quick-commerce, not harvested** — scraping
the live catalogue stays forbidden, so "every L3 Blinkit has" is a standing
goal in [[07-open#O11]], not a completed claim.

`car charger` used to resolve to **Phone charger** — a confidently wrong
answer, which is worse than an unresolved one. `Automotive` fixes it: an
exact leaf name now beats the synonym that was catching it.

## Sensitive leaves — 11

`Antacid` · `Antiseptic liquid` · `Baby cereal` · `Bandages` · `Condoms` ·
`Infant formula` · `Menstrual cup` · `ORS sachets` · `Paracetamol` ·
`Pregnancy test kit` · `Sanitary pads`

Two-sided rule: sensitive leaves are excluded both as **triggers** (one in the
basket silences the engine) and as **candidates** (never suggested). The
silence is unexplained on purpose — [[05-decisions#D12]].

They still **resolve** normally. Sensitivity gates suggestion, not lookup.

## Servable occasions — 30 of 42

**Dishes (22, all servable):** Aloo gobhi · Biryani · Chole · Dal makhani · Dal tadka · Dosa · Idli · Jeera rice · Kadhi · Khichdi · Maggi noodles · Masala chai · Palak paneer · Paratha · Pasta · Poha · Raita · Rajma · Sandwich · Shahi paneer · Upma · Veg pulao

**Events (2 of 9 servable):** Birthday party · Weekly groceries

**Situations (6 of 11 servable):** Gift for a Marvel fan · Gift for an anime fan · PC setup · School stationery · Office supplies · Office wear essentials

Use only these in a demo — the rest correctly answer *"I know this
occasion, but my list isn't complete enough to be useful"*. Why that is
evidence rather than debt: [[07-open#O3]].

`PC setup`, `School stationery`, `Office supplies` and `Office wear
essentials` are S5_authored (2026-07-30), same mechanism as Birthday party /
gift-for-a-fan. `School stationery`'s aliases deliberately include
`"first day at school"` — the exact phrase that failed live earlier in the
same session that built it.

The two "gift for an X fan" situations are S5_authored (Phase 7 §Part C) —
same mechanism, same standing as Birthday party / Weekly groceries: a
hand-authored, realistic list, not copied from `core_items.csv`, that
auto-accepts alone in the gate as a stated requirement.

## Clarify-then-draft occasions (Phase 8) — 8 of the 30 servable

`chat.py` asks budget (and, where marked, a quantity question) before
generating a list for these 8 — everything else, including every dish,
keeps the pre-Phase-8 instant auto-add. Config:
`phase8/data/occasion_clarify_config.csv`.

| Occasion | Asks quantity? | Quantity unit |
|---|---|---|
| Birthday party | yes | guests |
| Weekly groceries | yes | people in the household |
| PC setup | yes | workstations |
| School stationery | yes | students |
| Office supplies | yes | people |
| Gift for a Marvel fan | no | — single-recipient gift |
| Gift for an anime fan | no | — single-recipient gift |
| Office wear essentials | no | — personal accessories, not per-head |

## Ubiquitous leaves — 2

`Onion` · `Salt`

Excluded from suggestion because suggesting them is never informative.

⚠️ **`taxonomy_seed.csv` marks TEN leaves ubiquitous, and that column is
only a seed.** `phase2/gate.py:mark_ubiquitous()` wipes every flag and
recomputes it from measured occasion frequency (`UBIQUITY_CUTOFF`, >40% of
occasions) on every `run_phase2.py`. Only Onion and Salt actually clear that
bar.

So between `load_taxonomy.py` and `run_phase2.py` this count reads **10 and
means nothing** — it is a half-finished rebuild, not a state of the system.
Sample it only after the *complete* rebuild sequence
([[01-runbook#Rebuild the catalogue after editing taxonomy or category aliases]]).
See [[06-gotchas#G18]] — this cost time on 2026-07-31.

## Words that resolve to no LEAF — but now do resolve to a CATEGORY

`GENERIC_TERMS` in `build/resolve.py` (tier 0b). These are L1/L2-level words,
not leaves, so resolving them to a leaf would be inventing a category
([[05-decisions#D7]]):

```
daily essentials, essentials, food, food item(s), food product(s), foods,
fresh fruit(s), fresh groceries, fresh vegetables, fruit(s), groceries,
grocery, grocery items, household items, item(s), online groceries,
product(s), provisions, sabzi, snack(s), stuff, things, vegetable(s), veggies
```

Note `sabzi` — the Hinglish generic is guarded too.

**Since Phase 10 these are no longer dead ends.** D7 called them "L1/L2-level
words, not leaves" — there is now a level for exactly that, so `snacks`,
`groceries`, `vegetables` and `sabzi` resolve through
`phase10/category.py` to a CATEGORY and the shopper gets that shelf's real
contents. D7 is unweakened, not overturned: they still resolve to no leaf,
which is what it actually said. See [[05-decisions#D16]].

## Category aliases — 82

The L1/L2 counterpart of `leaf.synonyms`, in `category_alias`, loaded from
`phase10/data/category_aliases.csv` by `phase10/load_categories.py`. This is
where `crockery`, `garments`, `kapde`, `bartan`, `car accessories` and
`college books` live. Same rule as G13: **never patch that table directly** —
the loader rebuilds it from the CSV.

The loader refuses any alias naming a category the taxonomy lacks, and
reports (without rejecting) aliases that are also a leaf name or synonym.

Verified examples:

| Input | Resolves to | Tier |
|---|---|---|
| `Automotive` | Automotive (L1) | exact |
| `crockery` | Kitchenware & crockery (L2) | alias |
| `womens clothing` | Women's clothing (L2, not its parent) | alias |
| `crokery` | Kitchenware & crockery | trigram |
| `fashon` | Fashion & accessories | trigram |
| `stationary` | Stationery & office | trigram |
| `kichin` | Kitchenware & crockery | **alias, not trigram** |

⚠️ `kichin` is a hand-written row on purpose. Measured:
`similarity('kichin','kitchen') = 0.154`, below the `0.42` floor — and a
floor low enough to admit it also admits `similarity('fashion','staples')`,
an alias of a completely unrelated L1, at the same score. No threshold
separates them, so the table carries it. That is [[05-decisions#D2]]
again, one level up.

## Hinglish that works

Carried by the synonym table (439 entries), not by the model — see
[[05-decisions#D2]]. Verified examples:

| Input | Resolves to | Tier |
|---|---|---|
| `doodh` | Toned milk | synonym |
| `chawal` | Basmati rice | synonym |
| `kothmir` | Coriander leaves | synonym |
| `atta` | Whole wheat atta | synonym |
| `namak` | Salt | synonym |
| `aloo` | Potato | synonym |
| `maggi noodel` | Instant noodles | trigram |

⚠️ Anything in the synonym table is **training data**, not a test. Phase 5's
leak guard excludes registered synonyms from the synthetic sample for exactly
this reason ([[05-decisions#D11]]).

## Demo script that exercises everything

```
I need milk, atta and paneer      → add_items, 3 resolved
doodh bhi chahiye                 → Hinglish add
what do I need for rajma          → occasion, 15 items OFFERED as a tick
                                    list (nothing added until you commit)
build my cart under 400           → downgrades, omissions, badges
remove paneer                     → cart rebuilds to match
kitchen items                     → browse_category, real shelf contents
kichin items                      → same shelf, misspelled
mens clothing                     → browse_category, L2 not its parent
show me power tools               → honest refusal, no sales pivot
what do you sell                  → the factual L1 list
```

⚠️ `add snacks` used to be in this script as "honest refusal (generic
guard)". It no longer refuses — `snacks` is a category word and now
resolves to the Snacks & munchies shelf ([[05-decisions#D16]]). It still
resolves to no LEAF, which is all D7 ever claimed.

Switch to the **All-sensitive basket** persona to see the engine abstain in
silence — the list renders in full and the suggestion is simply absent.
