# Deck metrics — pull sheet

Everything numeric in this project, pulled into one place for building the
final deck. **Source of truth stays [`vault/04-numbers.md`](vault/04-numbers.md)**
— if a number here ever disagrees with that file, that file wins; re-copy
from there. This doc exists so slide-building doesn't require re-reading
seven files each time.

Every number carries its **claim strength** from the vault's own discipline —
keep that tag on the slide, or in speaker notes at minimum. Presenting a
`mechanism_only` or `upper_bound` number as if it were `measured` is exactly
the kind of overclaim this whole project has been built to avoid.

| Tier | Means | Deck-safe framing |
|---|---|---|
| `measured` | real inputs, real mechanism, hand-labelled truth | Quote freely as a result |
| `measured_synth` | real mechanism, authored inputs | Say "on a synthetic test set" |
| `upper_bound` | true value is strictly lower | Say "ceiling of," never "achieved" |
| `mechanism_only` | plumbing real, population invented | Say "the engine does this," never "customers do this" |
| `not_measurable` | needs production access | Say "not yet measurable — needs live users" |

---

## 1. The one-line pitch

**Problem statement (fixed):** increase the share of Monthly Active
Customers who buy from at least one new category each month — for Blinkit,
Indian 10-minute quick commerce.

**What's built:** a chat-first grocery assistant — resolves free text
(including Hinglish) to Level-3 categories, assembles lists for occasions,
suggests exactly one adjacent category with a reason, builds a budget-fitted
cart.

**Status:** 8 phases, 138/138 automated checks passing, 31/31 vault-accuracy
checks passing. Zero live users — every metric below is either a real
measurement on real/synthetic test data, or an honest mechanism description.

---

## 2. Headline resolution metrics

| Metric | Value | Claim strength | n |
|---|---|---|---|
| Resolution accuracy (real corpus strings) | **85.9%** | `measured` | 128 |
| Resolution false-positive rate (real corpus) | **4.2%** | `measured` | 128 |
| Resolution accuracy (synthetic) | 95.7% | `measured_synth` | 23 |
| Resolution false-positive rate (synthetic) | 0.0% | `measured_synth` | 23 |
| Occasion resolution accuracy | **100.0%** | `measured` | 33 |
| Occasion false-positive rate | **0.0%** | `measured` | 33 |

**The headline story for the deck:** Phase 1 self-reported 100% on its own
15 training strings (memorisation). An independent 128-string test set,
mined from real corpus data *without reference to the leaf table*, measured
81.2% with a 12.6% false-positive rate — the resolver was inventing a
category more than 1 in 8 times (`food` → *Cat food*, `snacks` → *Dark
chocolate*). After the fix (disabling an unreliable embedding-similarity
tier): **85.9% accuracy, 4.2% false positives.** This before/after pair —
81.2%→85.9% and 12.6%→4.2% — is the single strongest "we measured, found a
real problem, fixed it, proved the fix" slide in the whole project.

Resolver precision by tier (n=128, the measurement that triggered the fix):

| Tier | Precision | Note |
|---|---|---|
| Exact match | **100%** | |
| Synonym match | **100%** | Primary path for Hinglish |
| Trigram (fuzzy) | 50% | Typo tolerance |
| Embedding (now disabled) | 22% | Correct matches scored *lower* than wrong ones — no threshold fixes this |

**Phase 0 Hinglish probe** (why the architecture is synonym-first, not
embedding-first):

| Pair type | Cosine similarity |
|---|---|
| English ↔ English, related | 0.75 |
| Hinglish ↔ English | **0.22** |
| Unrelated controls (noise floor) | 0.17 |
| `atta` ↔ `wheat flour` | **0.06** — below every control |

---

## 3. Catalogue scale

| Thing | Count |
|---|---|
| Leaves (L3 categories) | **217** |
| L1 parent categories | **17** |
| Synonyms | 439 |
| Sensitive leaves (never suggested) | 11 |
| Ubiquitous leaves (excluded from suggestion) | 2 — Onion, Salt |
| Products | 655 — 13 real (2.0%), 642 synthetic |
| Occasions | 42 = 22 dish + 9 event + 11 situation |
| Servable occasions (pass 75% core-recall bar) | **30** |
| Corpus mentions mined | 10,420 |

**Catalogue growth this project cycle** (useful as a "scope of build" slide):

| | Original | +Merch (Phase 7) | +Tech/stationery/fashion |
|---|---|---|---|
| Leaves | 164 | 178 (+14) | **217** (+39) |
| L1 categories | 14 | 15 (+1) | **17** (+2) |
| Products | 496 | 538 (+42) | **655** (+117) |
| Servable occasions | 24/36 | 26/38 (+2) | **30/42** (+4) |

New L1 categories added beyond the original grocery/household taxonomy:
`Pop culture & fandom` (merch — action figures, apparel, posters, franchise
terms carried only in synonyms), `Stationery & office`, `Fashion &
accessories` (deliberately scoped as accessories, not clothing — Blinkit
doesn't sell full apparel). `Electronics accessories` expanded from 5 to 18
leaves (added full PC/workstation coverage: laptop, monitor, keyboard,
mouse, webcam, etc.).

---

## 4. New-category / cross-sell mechanism (mechanism_only — not customer behavior)

| Metric | Value | Claim strength | n |
|---|---|---|---|
| Adjacency cross-L1 share | 89.1% | `mechanism_only` | 119 |
| New-parent crossing rate | 86.4% | `mechanism_only` | 22 |
| Illumination reachable share | 18.3% | `upper_bound` | 164 |
| Repeat rate (60-day) | 0.0% | `mechanism_only` | 1 |
| Actual metric lift (the real North Star) | **null** | `not_measurable` | — |

⚠️ **These two numbers (89.1%, 18.3%) were computed against the 164-leaf/14-
category catalogue and are now stale** after today's expansion to 217
leaves/17 categories. Recompute via `phase5/report.py` before quoting them
in the final deck.

**Deck framing for this section:** the North Star itself
(`actual_metric_lift`) has never been measured — there are no live users.
What *is* real: the ranking mechanism is deliberately engineered to favor
new categories (a 1.6× score multiplier when a candidate's parent category
is untouched by the user, `p3config.NOVELTY_BONUS`), capped by a breadth
quota (at most 2 of every 5 suggestions may repeat an already-owned
category, `QUOTA_K=2/QUOTA_M=5`) so the mechanism rotates instead of
fixating. 89.1% of *logged test suggestions* crossed into a new category —
that's evidence the engine behaves as designed, not evidence a real
customer would buy.

---

## 5. Engineering rigor (the "we didn't just build it, we verified it" slide)

| Suite | Checks passing |
|---|---|
| Phase 1 — catalogue + resolution | 10/10 |
| Phase 2 — knowledge layer | 8/8 |
| Phase 3 — engine | 28/28 |
| Phase 4 — surfaces | 53/53 |
| Phase 5 — instrumentation | 13/13 |
| Phase 6 — chat + cart | 14/14 |
| Phase 7 — live fallback / pivot / merch | 12/12 |
| **Total** | **138/138** |
| Vault-documentation accuracy checks | 31/31 |

Auto-accept rate in the knowledge-agreement gate: **52%** (the original
design assumed the review queue would be a minority — it's actually the
majority; 325 pairs currently sit unread in review, none of them reachable
by the engine until a human confirms them).

---

## 6. Honest gaps (good for a "what we'd do with more time" slide)

- **No live users, no A/B test, no measured metric lift** — the actual
  North Star has never been observed. Structural, not an oversight.
- **Intent-classification accuracy is unmeasured** — the chat classifier has
  no hand-labelled test set (unlike item resolution, which does).
- **Real product coverage is 2.0%** — Open Food Facts rate-limited the
  harvest; the rest is synthetic and honestly badged as such.
- **The "sales-pivot persona" pull-through is unmeasured** — whether the
  playful off-topic redirect actually drives a click is not instrumented
  yet, even though it's the feature most directly aimed at "products you
  don't know you need."

---

*Generated 2026-07-30 from `vault/04-numbers.md`, `vault/08-taxonomy.md`,
`phase3/p3config.py`, and this session's catalog-expansion work. Regenerate
by re-reading those files if the catalogue changes again.*
