# MVP — deferred work

Things that are **known, measured, and safely deferrable**. Nothing here blocks
the build from continuing.

Four items were triaged **out** of this file because they would break the MVP
if left. Two were resolved during Phase 2 — see
[Escalated](#escalated--resolved-not-deferred) at the bottom. The third was
found by Phase 5, escalated, decided and fixed the same day. The fourth was
found 2026-07-29 while investigating category coverage, escalated, decided
and fixed the same day — see the second resolved entry below.

Status as of 2026-07-31, after Phase 10 (category browsing, reachable RAG,
honest refusal). Every number below was
measured, not estimated — re-run `phase5/measure_occasion_resolution.py`,
`phase5/report.py`, `phase2/verify_phase2.py` and `build/verify_phase1.py`
to refresh.

---

## ✅ Shipped 2026-08-04 — `phase12/` the need engine

**The problem.** Everything through Phase 11 went `QUERY -> PRODUCT`.
`resolve()` correctly refused *"I'm hosting fifteen people tonight"* — it
names no product — and the shopper got an honest failure to a question that
was answerable. Situational requests were the largest class of thing the app
could not do, and the chitchat fallback for anything else it didn't
recognise was blind: `_topic_pick` matches one word against authored
synonyms, and past that `pick_pivot` rotated through a hardcoded pool of
five L1s regardless of what was said — the "sells a ball pen no matter what
you type" complaint.

**The fix: one new stage, `QUERY -> NEEDS -> CONCEPTS -> retrieval ->
PRODUCTS`**, not a rewrite. `needs.py` turns a situation into ranked need
groups with searchable concepts (one bounded Groq call, three worked
examples that teach the *shape*, not a lookup table — none of them appear in
the 55-query eval set). `retrieve.py` grounds every concept in the real
taxonomy through a five-tier hybrid (exact/synonym/inferred-alias/FTS/
trigram), never returning a default when nothing clears the floor.

**Ingestion enrichment.** `leaf_enrichment` (new table, separate from
`leaf` on purpose — D6's provenance split, enforced by schema: it has no
column that could hold a factual claim) carries inferred search metadata —
generic type, functional needs, problems solved, contexts — for all 264
servable leaves, derived once by `enrich_leaves.py`, idempotent by content
hash.

**The ball-pen fallback is gone.** `pick_pivot(..., allow_blind=False)` is
the only way `chat.py` calls it now, which stops it reaching the two tiers
that never read the message. `associate.py` replaces them: derive the topic,
search the real catalogue, pitch only when both a relevance gate and a
retrieval floor pass. *"When is the new Spider-Man movie"* now finds actual
Spider-Man merchandise; *"explain quantum entanglement"* gets nothing sold
at it.

**A quieter bug the no-digit guard never caught:** asked to explain physics,
the chitchat model explained physics — a confident, unsourced fact shipped
by a grocery app. Not a numeral in sight, so the digit rule never saw it.
Fixed with an explicit refusal instruction.

13 suites, 212 checks, `vault_check` 33/33. 55-query generalisation eval:
100% zero-default-fallback, 98.2% grounded, 78% all-checks-pass on the 50
unseen queries. Three real bugs found by reading what the eval actually
retrieved (not just its pass/fail count) and fixed the same day: a
sensitive-leaf leak, and two instances of a shared-generic-word hijack
("food", then "set"). See **D20**, [[04-numbers#Phase 12]].

---

## ✅ Shipped 2026-08-04 — Phase 12 (whole-hour delivery + deployable)

**Delivery picker finished.** Slots are whole hours (`2 PM`, not `6:15 PM`)
across **7 dated days** in a dropdown, with today's passed hours omitted.
The word *"guaranteed"* is gone from every row — an hour appears only if it
can be delivered, so the list is the promise, stated once under the picker.
See **D15**.

**Design-system pass.** The dropdown had shipped with `#ccc` / `#666` /
`8px` / `15px` hardcoded inline and in CSS, and `.select-hide` was
`display:none` — which cannot be transitioned, so the "Blinkit animation"
that was asked for did not exist. Now tokenised, animated, with a chevron
that rotates.

**The chevron bug you kept seeing.** `openDock()` set it correctly but only
ran on tap, so a freshly loaded collapsed dock showed the hard-coded `▾`
from the HTML. The glyph is now drawn in CSS off `.is-open` alone — one
source, cannot drift.

**§8.2 narrowed (D18).** The home screen now carries a Blinkit icon. The
rule was protecting against *other* companies' marks; the check was
matching one hardcoded string and would have passed a page containing
"Zepto". It now checks the rule.

**Made deployable (D19).** Four things tied the app to this laptop:
`config.py` exiting at import without the parent `.env`; the Groq client
living in the parent tree; `embedder()` loading a 90 MB model that nothing
reads; and `preflight()` only running under `__main__`, which gunicorn
never executes. All four fixed — plus `requirements.txt`, `render.yaml`,
`wsgi.py`, `.gitignore` and a `deploy/seed.sql` dump, because the build
scripts need the parent's corpus and cannot run on a host.

12 suites, 196 checks, `vault_check` 32/32.

---

## ✅ Shipped 2026-07-31 — Phase 11 (propose, don't auto-add)

Live feedback: *"it generates a huge list within a paragraph which is hard
to read and automatically adds it to the list."*

Two faults, and the second matters more. Asking for rajma wrote **15 rows
to `list_line`** and announced it afterwards; the reply named six of them
and hid the rest behind "and 10 more", so nine items were unreachable
without leaving the chat. Deleting rows was the only correction available.

Now: every generated set goes to `list_proposal` and renders as a tick
list. **Zero rows written until "Add selected."** Unticked items are
discarded. Three branches changed — occasion, the live RAG fallback (which
had been writing *model-proposed* items unasked, the weakest provenance in
the app), and the category browse.

Half the backend already existed: `/api/occasion/draft/commit` has taken a
`leaf_ids` subset since Phase 8, with a docstring reading *"the per-item
checkbox UI the plan deferred"*. Both flows now share one widget.

⚠️ `list_proposal` is deliberately **not** `occasion_draft` — that table
drives a wizard whose handler intercepts every following turn, so merging
them would make "build my cart" typed after a rajma list get swallowed.
Written up as **D17** in [vault/05-decisions.md](vault/05-decisions.md).

**Found while testing, unrelated:** a leading article killed occasion
resolution — `what do I need for a birthday party` matched nothing while
`...the birthday party` worked. One word in `_LEADING_POSSESSIVE`.

10/10 `phase11/verify_phase11.py`; full sweep green across all 12 phases.

---

## ✅ Shipped 2026-07-31 — Phase 10 (category browsing)

Five live complaints at once: car / garments / crockery / college books not
recognised, "kichin items" not understood, "kitchen items" answered with a
Ballpoint pen pitch, and *"Have we even implemented RAG? it doesn't seem to
recognize anything other than what's already hardcoded."*

Four were real defects, and the RAG one was the most instructive: **it had
been implemented since Phase 7 and had effectively never run.**
`phase7/live_suggest.py` was reachable only from `chat.py`'s `occasion`
branch, and nothing a shopper types about a *category* classifies as an
occasion. Widening its reach also exposed a real hazard — see
[vault/06-gotchas.md](vault/06-gotchas.md) G17.

Shipped:

- **`browse_category` intent** + `phase10/category.py`, resolving L1/L2 names
  through exact → alias → trigram. Until now the app could only resolve a
  LEAF, so a category name had no branch to land in at all.
- **`category_alias`** (82 rows) — the `leaf.synonyms` counterpart one level
  up, loaded from CSV by `phase10/load_categories.py`.
- **RAG reachable everywhere**, and simultaneously **tightened**:
  live-fallback candidates must resolve `exact`/`synonym`, never `trigram`.
- **Honest refusal** replacing the sales pivot as the catch-all for "I
  didn't understand", with a floored "nearest shelf" hint that stays silent
  rather than naming something irrelevant.
- **+47 leaves** — apparel (men's/women's clothing), kitchenware & crockery,
  books & reading, and a new `Automotive` L1. `car charger` no longer
  resolves to *Phone charger*.
- **The Ballpoint pen bug**: `_catalog_gap_pick()` never got the de-dup
  exclusion `_seeded_evergreen_pick()` was given in an earlier round —
  `pivot_log` showed it on 9 of the last 13 pivots. Three lines.

⚠️ **This reverses a documented decision.** Apparel was deliberately excluded
because Blinkit sells none; the user asked for it explicitly. Written up as
**D16** in [vault/05-decisions.md](vault/05-decisions.md) rather than
silently contradicting D6. What is *not* claimed — full Blinkit L3 parity —
is tracked as O11 in [vault/07-open.md](vault/07-open.md).

11/11 `phase10/verify_phase10.py`; full sweep green across all 11 phases.

---

## ✅ Shipped 2026-07-29 — Phase 7

Live LLM-suggest-then-revalidate fallback for occasions the deterministic
cascade doesn't recognise (`phase7/live_suggest.py`), a playful off-topic
sales-pivot persona (`phase7/pivot.py`), and a new "Pop culture & fandom" L1
catalog domain (14 leaves, 42 synthetic products, 2 new S5_authored
occasions). Full writeup: [[05-decisions#D14]] and
[[04-numbers#Phase 7 — live fallback, pivot persona, merch catalog]].
12/12 new `phase7/verify_phase7.py` checks pass; all other phase suites
re-verified green afterward. One residual, honestly logged, not closed:
[[07-open#O9]].

---

## ✅ Escalated 2026-07-29, decided, and fixed the same day

### ~~The occasion resolver silently substitutes the wrong dish~~ — now honest

**Resolved 2026-07-29.** `phase3/engine.py:resolve_occasion()` had its own
embedding-fallback tier, separate from `build/resolve.py`'s product resolver.
Phase 5 disabled the product twin ([[05-decisions#D3]]); nobody applied that
finding to the occasion twin until now ([[05-decisions#D13]]).

| | Before (embedding ON) | After |
|---|---|---|
| occasion accuracy | 87.9% | **100%** |
| occasion false-positive rate | 26.7% | **0.0%** |
| `matar paneer` | Palak paneer's list (0.681) | honest miss |
| `kadhai paneer` | Shahi paneer's list (0.788) | honest miss |
| `biryani rice` | Jeera rice (0.684) | honest miss |

Re-verified across every phase (**1: 10/10 · 2: 8/8 · 3: 28/28 · 4: 53/53 ·
5: 13/13 · 6: 14/14**).

**What was given up.** The embedding tier could fuzzy-match near-miss phrases
to a neighbouring dish — e.g. `what do i need for khichdi` was mapping to
*Rajma* (0.62). That rescue is gone; coverage gaps must be filled with real
occasion rows (see `PROMPT_fix_category_coverage.md` §1B), not guessed.

**Resolved 2026-07-29:** Added missing dishes (`khichdi`, `biryani`,
`idli`, `dosa`) to the occasion table and verified they pass the core-recall
bar (servable dishes: 18 -> 22).

**Resolved 2026-07-30:** The workstation/office domain (§1C) — the user
asked directly, naming the specific failure (*"what should i have for my pc
setup gives no answer"*). See [[07-open#O10]] for the full writeup:
13 new tech leaves under the existing Electronics accessories L1, a new
Stationery & office L1, a new Fashion & accessories L1 (accessories only —
Blinkit doesn't sell full apparel), and four new occasions (`PC setup`,
`School stationery`, `Office supplies`, `Office wear essentials`).

**Also found and fixed 2026-07-30, deeper than the ticket:** live-testing
`"what should i have for my pc setup"` in the browser kept hitting the live
fallback instead of the freshly-authored `PC setup` occasion — even after
restarting the server. Root cause was NOT this session's new occasion, it
was **the original "what do I need for X" wrapper fix from earlier
2026-07-29** (the one in the section above): `assemble()` and
`detect_multi_intent()` both run `budget.strip_budget()` on the text BEFORE
calling `resolve_occasion()`, and `strip_budget()` unconditionally deletes
the bare word `"for"` as budget noise. Every wrapper pattern in
`_OCCASION_WRAPPER` *required* the literal word `"for"` to fire — so it
never actually matched via the real chat path, only in a direct
`resolve_occasion()` call that bypasses `strip_budget()` (which is exactly
what that morning's verification script did). **The app's own ghost-text
placeholder — `"try: what do I need for {X}?"` — had likely never worked
through the live chat interface this entire session.**

Fixed by making `"for"` optional throughout `_OCCASION_WRAPPER`
(`phase3/engine.py`) instead of required, and adding a `_LEADING_POSSESSIVE`
strip pass for `"my "`/`"the "` (`"what should i have for MY pc setup"`
strips down to `"my pc setup"`, which no occasion phrase starts with).
Verified all 30/30 servable occasions resolve through the actual
`engine.assemble()` call (not just direct `resolve_occasion()`) — the
distinction that hid this bug from the earlier verification.

One more layer: `Gift for a Marvel fan` / `Gift for an anime fan` (this
session's own Phase 7 occasions) have `"for"` baked into their own
canonical `phrase`, so `strip_budget()` was eating that too, making them
unreachable by their own name. Fixed by adding the post-strip form (`"gift
a marvel fan"`, `"gift an anime fan"`) as an alias for each — same
data-not-code fix as everything else here.

Also recovered a live-only DB patch (the `Maggi noodles` alias fix from
2026-07-29) that had silently reverted on this session's later
`run_phase2.py` re-runs because it was never written back to
`phase2/data/occasions.csv` — see [[06-gotchas#G13]].

All 30/30 servable occasions + the wrong-dish honesty cases re-verified
through `assemble()` directly (not just `resolve_occasion()`), and the full
phase suite + `vault_check.py` re-run clean afterward.
`School stationery`, `Office supplies`, `Office wear essentials`), all 100%
core-recall.

<details>
<summary>The original escalation, kept for the record</summary>

Historical note only — the sub-bug this section originally documented (the
embedding tier substituting a different dish) is fixed above. Kept as
context for the wrapper-phrasing regression below, which the same fix
introduced.

**Found 2026-07-29.** Reproduced live, through the actual chat endpoint:

| User asks | Bot confidently replies (real ingredients for a different dish) | via |
|---|---|---|
| `what do I need for matar paneer` | Palak paneer's list (Spinach is the tell) | embedding 0.681 |
| `what do I need for kadhai paneer` | Shahi paneer's list | embedding 0.788 |
| `what do I need for biryani rice` (direct engine call) | Jeera rice | embedding 0.684 |

This is exactly the failure C1 and Design Goal 6 exist to prevent, on the one
path that was never subjected to either. Full write-up:
[`PROMPT_fix_category_coverage.md`](PROMPT_fix_category_coverage.md).

</details>

### ~~Disabling the embedding tier broke "what do I need for X?" for all 22 old dishes~~ — now fixed

**Found and resolved 2026-07-29, same session as the fix above.** Turning off
`ENABLE_OCCASION_EMBEDDING_TIER` was the right call (see above), but the
embedding tier had quietly been doing a second job: its cosine-similarity
fuzziness tolerated wrapper phrasing, so `"what do i need for rajma"` still
landed close enough to `phrase='rajma'` to match. With it off, exact/alias
matching compared the *entire* normalised string, so that phrasing returned
nothing for every servable occasion — not just the four new dishes — including
the app's own ghost-text placeholder (`"try: what do I need for {X}?"` in
`phase4/static/app.js`).

Not caught by `phase3/verify_phase3.py` (it doesn't test that phrasing
pattern) and not caught before this was escalated and fixed.

**Fix:** a deterministic `strip_occasion_wrapper()` in `phase3/engine.py`
(same shape as `budget.py`'s `strip_budget()`), applied as a **fallback
only** — the original phrase is tried first, so nothing that already worked
could regress from the fix itself.

While verifying the fix, one further gap surfaced: `"what do I need for
maggi noodles?"` still failed — not a regression, a pre-existing
alias-authoring gap. That occasion's stored `phrase` is `'maggi'` with
aliases `['instant noodles', '2 minute noodles']`; `'maggi noodles'` (which
matches its own `canonical_name`) had never been registered as a match
target, so it would have failed identically before today regardless of the
embedding tier being on or off. Fixed by adding `'maggi noodles'` to that
row's `aliases`.

**Result: 24/24 servable occasions now resolve via "what do I need for X?"
phrasing** (was 0/24 immediately after disabling the embedding tier).
Re-verified across every phase (**1: 10/10 · 2: 8/8 · 3: 28/28 · 4: 53/53 ·
5: 13/13 · 6: 14/14**) plus `vault/vault_check.py`. The wrong-dish cases
(`matar paneer`, `kadhai paneer`, `biryani rice`) still fail honestly — no
regression back to guessing.

---

## ✅ Escalated in Phase 5, decided, and fixed the same day

### ~~The resolver invents a category 12.6% of the time~~ — now 4.2%

**Resolved 2026-07-28.** Escalated rather than filed, decision taken, both
approved fixes applied to `build/resolve.py` and re-verified across every
phase (**1: 10/10 · 2: 8/8 · 3: 26/26 · 4: 19/19 · 5: 13/13**).

| | Before | After |
|---|---|---|
| overall accuracy | 81.2% | **85.9%** |
| false-positive rate | 12.6% | **4.2%** |
| `generic` input class | 33.3% | **100%** |
| `branded` input class | 86.7% | **73.3%** |

**What was given up.** The embedding tier was correctly resolving
`mother dairy paneer` and `mini mogra rice`; both are now missed. Eight strings
moved to correct, two moved to wrong. A real capability was traded away, not
merely a bug removed — brand phrases the synonym table does not cover are now
unreachable, and the right long-term fix is to add them as synonyms.

**Still open (not taken):** four trigram substring collisions — `ice cream` →
Fresh cream, `cocoa powder` → Dhaniya powder, `coffee maker` → Instant coffee,
`biscuits` → Dog treats. These need head-noun matching in the trigram tier,
which is a bigger change than the two that were approved. Re-run
`phase5/report.py` after any attempt.

<details>
<summary>The original escalation, kept for the record</summary>

Measured in Phase 5 on real corpus strings. Of 95 strings that have **no
correct answer**, 12 were handed a leaf anyway:

| The user types | The engine decides they meant | via |
|---|---|---|
| `vegetables` | Spinach | embedding 0.72 |
| `fruits` | Banana | embedding 0.73 |
| `snacks` | Dark chocolate | embedding 0.61 |
| `food` | Cat food | trigram 0.77 |
| `grocery` | Sugar | embedding 0.56 |
| `ice cream` | Fresh cream | trigram 0.79 |
| `cocoa powder` | Dhaniya powder | trigram 0.74 |
| `coffee maker` | Instant coffee | trigram 0.77 |
| `biscuits` | Dog treats | trigram 0.83 |

**Why this is not deferrable:** `snacks`, `vegetables`, `fruits` and
`groceries` are among the most likely words anyone will type into the box, and
Phase 4's ghost text actively invites free text. A grader typing `snacks` and
receiving *Dark chocolate* sees the failure mode the whole architecture claims
to prevent — §3's "deterministic decides, model assists" and the C1 taxonomy
join exist precisely to stop the product asserting things nobody said.

It also inverts the demo's own story. `food → Cat food` is the single worst
sentence this prototype could produce on screen.

**Recommended fix, in order of value:**

1. **Retire the embedding tier from the resolver.** 22% precision, and the
   correct matches score *lower* than the wrong ones, so no threshold
   separates them (see item 5). This alone removes 5 of the 12.
2. **Add a generic-term guard** — a small set of L1/L2-level words (`food`,
   `snacks`, `groceries`, `grocery`, `vegetables`, `fruits`, `items`,
   `products`) that resolve to **nothing**. This is a taxonomy fact, not a
   hack: they are category levels, not leaves. Removes 3 more.
3. **Require the head noun to match in the trigram tier.** `ice cream` /
   `fresh cream` and `biscuits` / `dog biscuits` are both modifier collisions.
   Bigger change; the first two are cheap and independent of it.

**Do not** fix this by raising `TRIGRAM_FLOOR` or `EMBED_FLOOR`. Every wrong
answer above already scores far over both floors, and raising them would
silently delete correct matches instead.

**This is a change to Phase 1's resolver, so it is your call rather than
something Phase 5 should quietly patch.** Re-running `phase5/report.py`
afterwards measures whether it worked.

*Outcome: options 1 and 2 approved and applied. Option 3 (head-noun matching)
declined as too large; it remains open above.*

</details>

---

## P1 — needed before the work is presented

### 1. The 325-pair review queue

The agreement gate queued 325 (occasion, leaf) pairs as single-source and
below the confidence threshold. They sit in `occasion_leaf` with
`status='review'` and are **not** read by the engine — only `auto_accept`
counts as knowledge, so nothing is currently wrong. But they represent real
undone work.

| Kind | Pairs |
|---|---|
| dish | 196 |
| event | 63 |
| situation | 66 |
| **total** | **325** |

(Was 251 as of 2026-07-28, 284 after khichdi/biryani/dosa/idli, 301 after
the Marvel/anime-fan occasions (Phase 7 §Part C). The `PC setup`/`School
stationery`/`Office supplies`/`Office wear essentials` situations added
2026-07-30 contributed most of the latest +24; small shifts elsewhere are
S2_llm's live Groq batch re-running non-identically across `run_phase2.py`
executions, not new occasions.)

**Why it can wait:** all 22 servable dishes are carried by S1, which
auto-accepts alone. The queue would *widen* those lists, not enable them.

**How to do it:** export to CSV, review in a spreadsheet, set
`status='human_confirmed'` for keepers. `gate.py` never overwrites a
`human_confirmed` row on re-run, so the work survives a rebuild.

**Do not** clear the queue by lowering `AUTO_ACCEPT_SIM`. That converts unread
pairs into unreviewed knowledge without anyone having looked at them.

---

### 2. Real product coverage is 2.6%

| Provenance | Products |
|---|---|
| `SYNTHETIC_LLM` | 483 |
| `REAL_OFF` | 13 |

**159 of 164 leaves have no real product at all.**

Open Food Facts rate-limited the loader mid-run and then blocked the session
entirely. Architecture §5.6 anticipated exactly this branch (*"thin coverage →
Tier C becomes primary, and the honesty badging carries more weight"*), so the
build is correct — just thinner on real data than intended.

**Why it can wait:** every row is badged, and `verify_phase1.py` asserts no
product claims a `REAL` price. Nothing misrepresents itself.

**How to do it:** `python build/load_off_products.py` once the throttle clears.
The loader is cached and resumable; it will fill in the 17 uncached categories
without re-fetching the 5 already held. Pace is already set to 10s.

---

### 3. ~~The resolution accuracy figure is not independently measured~~ — DONE

**Closed by Phase 5** (2026-07-28). 128 strings were mined from
`public.raw_mentions` by purchase-context grammar — never by leaf name, which
would have selected for resolvable strings — and hand-labelled, with "no
correct answer exists" as a valid label.

**Result: 81.2%, not the 100% Phase 1 reported.** Full breakdown in
[phase5/README.md](phase5/README.md).

Two corrections to what this item originally assumed:

- The corpus is **10,420** mentions, not 9,957. That figure is repeated
  throughout `phased_architectureMVP.md` and should be corrected there.
- The corpus contains **no Hinglish product nouns at all** — only Hinglish
  grammar (*kaise kare*, *cancel hua*). So mining it can never produce an
  independent Hinglish sample, and the C4 claim stays synthetic no matter how
  much of this corpus is labelled.

---

## P2 — worth doing, nothing depends on it

### 4. Twelve non-critical occasions are unservable

Below the 75% core-recall bar and correctly marked `servable=FALSE`, so they
fail visibly rather than serving a half-built list:

`Diwali` · `Guests coming` · `Holi` · `House party` · `Movie night` ·
`Picnic` · `Road trip` · `Exam night` · `Midnight cravings` ·
`Monsoon evening` · `New flat setup` · `Someone unwell`

**These twelve remaining failures are load-bearing evidence, not just debt.**
`Birthday party` and `Weekly groceries` were fixed by authoring
`data/event_lists.csv`, and both went to 100%. If those authored lists had
trivially satisfied the core-recall check, every event would have passed. They
did not — only the two that were authored did. That is what shows the check
measures something real rather than grading its own homework.

Cause is measured (`phase2/diagnose.py`): 24 of 30 missing core items had **no
votes at all**. Events have no ground-truth source the way recipes are ground
truth for dishes.

**The fix is authoring, not tuning.** A second LLM pass would not help — C2
exists to stop that kind of self-agreement. Either author event lists (the
half-day §6.7 budgets) or leave them unserved.

**Do not** lower `CORE_RECALL_BAR` or edit `data/core_items.csv` to match what
the pipeline found. The core items were written before the pipeline ran
specifically so they could not be tuned to flatter the result.

### 5. ~~The embedding tier contributes nothing~~ — worse: it is the main source of error

**Superseded by Phase 5's measurement.** The old note said the embedding tier
fired zero times on the self-authored test set, and framed the choice as "keep
it as insurance, or drop it for simplicity". On real corpus strings it fires
often, and it is **wrong most of the time**.

Precision by tier, real sample (n=128):

| Tier | Correct | Wrong | Precision |
|---|---|---|---|
| exact | 5 | 0 | **100%** |
| synonym | 7 | 0 | **100%** |
| trigram | 7 | 7 | 50% |
| embedding | 2 | 7 | **22%** |

**A threshold cannot fix it.** The two correct embedding matches scored 0.69
and 0.56. The seven wrong ones scored 0.73, 0.72, 0.61, 0.58, 0.56, 0.56 and
0.58. The wrong answers score *higher* than the right ones, so the
distributions do not separate and no value of `EMBED_FLOOR` keeps the wins
while dropping the losses.

**Resolved 2026-07-28** — the tier is now off behind `ENABLE_EMBEDDING_TIER`
in `build/resolve.py`, kept rather than deleted so the decision stays visible
and reversible.

§7.1's framing of embeddings as "the AI core" now needs rewriting in the report
on evidence, not on taste: the resolver's accuracy comes from a hand-written
synonym table and trigram matching, and the neural component was the part that
invented categories.

**Note this does not make the project less "AI-native".** Embeddings still do
real work elsewhere — S3 in the Phase 2 agreement gate — and the copy layer is
still a language model. What changed is that a measurement decided where the
model belongs, which is Design Goal 3 working as intended rather than an
argument against it.

### 5b. Two brand phrases regressed and should come back as synonyms

Disabling the embedding tier cost `mother dairy paneer` → Paneer and
`mini mogra rice` → Basmati rice, which it had been resolving at 0.69 and 0.56.

**The right fix is the synonym table, not the model.** Adding brand-qualified
forms (`mother dairy paneer`, `amul paneer`, `mogra rice`) to
`data/taxonomy_seed.csv` restores them at 100% precision instead of 22%. Cheap,
and it moves `branded` back above its pre-fix 86.7%.

Re-run `phase5/measure_resolution.py` afterwards — the `branded` class row is
the one to watch.

### 6. Phase 3 must apply two filters

Not a bug, a requirement that is easy to forget and impossible to see if
missed. Gap detection **must** filter on:

- `occasion.servable` — or half-built event lists ship
- `leaf.ubiquitous` — or every recipe suggests salt (currently `Onion`, `Salt`)

`phase2/README.md` states this; repeating it here because Phase 3 is where it
gets forgotten.

### 7. Environment

Docker Desktop must auto-start with Windows or the 3 AM scheduled task and the
whole `mvp` schema become unreachable. The parent project already logged this
(`Discovery Engine/TODO.md`) and it has bitten once.

---

## Recorded, not to be solved

Facts that belong in the report's limitations section rather than an engineering
queue:

- **The auto-accept rate is 46%, not the "minority" review queue §6.5 assumed.**
  The design assumption is falsified. Logged in `gate_run` on every run
- Prices are synthetic for **every** product, including the 13 real ones — OFF
  is a food-facts database, not a retail catalogue (edgecase C3)
- The catalogue is 164 leaves, not the 1,000 the L3 thesis describes. Adjacency
  metrics will read more favourably on a small tree than a large one
  (edgecase 5.5)
- No live users, no A/B, no claimed metric lift

---

## Escalated — resolved, not deferred

Two items were deliberately **kept out** of this file because deferring them
would have broken the MVP. They were raised directly and fixed the same
session rather than filed here.

| Was | Now |
|---|---|
| **`Birthday party` not servable** (2/4 core recall) — the flagship demo occasion, already a built screen in the published design and named in `problem_statementMVP.md` §6.3 and `design_brief_prompt.md` §4 | **Servable, 4/4 (100%)** |
| **`Weekly groceries` not servable** (0/4) — backs the widget's populated state and the Sunday-list surface | **Servable, 4/4 (100%)** |

Phase 4 would otherwise have built screens with no data behind them, and Phase
3's gap detection filters on `occasion.servable`, so both would have returned
nothing at runtime.

**Fix:** a new source, `S5_authored` (`phase2/data/event_lists.csv`). Events
have no ground-truth source the way recipes are ground truth for dishes, and
§6.7 budgets human time for exactly this. Scope was held to the two occasions
that blocked the build — authoring all fourteen would be the bulk
hand-authoring the original requirement asked to minimise.

An authored list is a *stated requirement*, not an inference, so it carries the
same standing as an ingredient list and auto-accepts alone in the gate, for the
same reason S1 does.

**Servable occasions: 18 → 20.** Auto-accept rate 46% → 49%.
