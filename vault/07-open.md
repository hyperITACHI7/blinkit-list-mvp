---
type: backlog
answers:
  - what work is outstanding
  - what should I not "helpfully" fix
updated: 2026-07-30
---

# 07 · Open work

Ordered by what a reader of the finished project would notice first. Nothing
here blocks the demo. The canonical longer form is [[TODO]]; this is the
agent-facing summary. (That link resolves only when `MVP/` is the vault root,
not `MVP/vault/` — see [[START-HERE#Opening this in Obsidian]].)

---

## O1 · The 325-pair review queue
**P1.** `occasion_leaf` holds 325 pairs at `status='review'` — single-source
and below threshold. They are **inert**: only `auto_accept` and
`human_confirmed` are read, so nothing is currently wrong.

*Fix:* export to CSV, review, set `status='human_confirmed'`. `gate.py` never
overwrites a confirmed row, so the work survives a rebuild.

🚫 **Do not** clear the queue by lowering `AUTO_ACCEPT_SIM`. That converts
unread pairs into unreviewed knowledge without anyone having looked.

---

## O2 · Real product coverage is 2.6%
**P1.** 13 of 496 products are real ([[04-numbers#Catalogue and knowledge]]).
Open Food Facts rate-limited the harvest; §5.6's Tier-C fallback filled the
rest synthetically. Every synthetic row is badged, so this is a coverage
weakness rather than a correctness one.

---

## O3 · Twelve occasions are unservable
**P2.** Below the 75% core-recall bar and correctly marked `servable=FALSE`:
Diwali, Guests coming, Holi, House party, Movie night, Picnic, Road trip,
Exam night, Midnight cravings, Monsoon evening, New flat setup, Someone unwell.

**These failures are load-bearing evidence, not just debt.** Birthday party and
Weekly groceries were fixed by authoring `phase2/data/event_lists.csv` and both
hit 100%. If authored lists had trivially satisfied the check, *every* event
would have passed. Only the two authored ones did — which is what shows the
check measures something real rather than grading its own homework.

Cause is measured: 24 of 30 missing core items had **no votes at all**. Events
have no ground-truth source the way recipes do for dishes.

🚫 **Do not** lower `CORE_RECALL_BAR` or edit `core_items.csv` to match what the
pipeline found. Those items were written before the pipeline ran precisely so
they could not be tuned to flatter the result.

---

## O4 · The embedding tier is dead weight
**P2.** Disabled ([[05-decisions#D3]]) but `leaf_embedding` is still populated
and the model still loads (~90 MB, ~30 s on first `/api/assemble`).

Decide: delete the tier and drop the table, or keep it as documented negative
evidence. Note §7.1 of the architecture calls embeddings "the AI core" and
needs rewriting either way — the resolver's accuracy comes from a hand-written
synonym table and trigram matching.

---

## O5 · Intent classification is unmeasured
**P1 — the most load-bearing gap now.** The Phase 6 classifier has **no
hand-labelled test set**. The 7 cases in `verify_phase6.py` prove the offline
fallback works; they are not a benchmark.

This is the same hole Phase 5 closed for resolution, and closing it the same
way is the obvious next piece of work: mine real messages, hand-label the
intent, report accuracy split by class, and keep "no clear intent" as a valid
label.

---

## O6 · Corpus size is misstated in the architecture doc
**P3.** `phased_architectureMVP.md` repeatedly cites **9,957** mentions. The
actual count is **10,420** ([[04-numbers#Catalogue and knowledge]]).

---

## O7 · Docker does not auto-start
**P3.** If Postgres is down, every script fails at `get_conn()`. `preflight()`
gives a clear message naming the container. Starting it automatically was
considered and rejected — silently starting infrastructure hides a real
failure.

---

## O8 · ~~The occasion resolver has a second, un-disabled embedding tier~~
**Resolved 2026-07-29.** Disabled via `ENABLE_OCCASION_EMBEDDING_TIER = False`
in `phase3/engine.py`, same evidence pattern as [[05-decisions#D3]]. First
measured occasion accuracy: **100%** / **0% FPR** on 33 hand-labelled phrases
([[04-numbers#Occasion resolution]]). Repro cases (`matar paneer`, `kadhai
paneer`, `biryani rice`) now return honest silence.

---

## O9 · The pivot persona's no-digit guard blocks dated fabrications only
**P2 — new 2026-07-29.** `phase7/pivot.py:validate_pivot()` rejects any
off-topic pivot line containing a digit, which structurally blocks a
fabricated *date* (a movie release date, a launch year) — see
[[05-decisions#D14]]. It does **not** guarantee the model never leaks any
fact about the user's actual question: a response like *"it's already out,
but have you seen our Superhero action figure?"* contains no digit and would
pass validation while still (weakly) answering the question.

Not closed because closing it fully would mean either banning topical
acknowledgement entirely (worse UX, and arguably not the ask — "a little
playful" implies some engagement with the topic) or adding a second,
heavier content classifier for "does this sentence assert a fact," which is
disproportionate to a chit-chat line that names no product but the one code
already chose. Logged rather than silently accepted.

*If revisited:* measure how often this actually happens on real chitchat
traffic before building a fix — the same "measure before tuning" discipline
[[05-decisions#D3]] and [[05-decisions#D13]] both demonstrate.

---

## O10 · ~~The workstation/office/tech-stationery domain~~ — resolved
**Resolved 2026-07-30.** Was logged at Phase 7 time as explicitly out of
scope (§1C of `PROMPT_fix_category_coverage.md`, `TODO.md`) — the user's
scope answer for Phase 7 was "add a merch/pop-culture category," not
workstation. The user came back and asked for it directly, naming the
specific failure: *"what should i have for my pc setup gives no answer."*

Grounded against Blinkit's live category page rather than guessed
([[08-taxonomy]]). Added: 13 leaves under the existing Electronics
accessories L1 (Computers & laptops, Computer peripherals, Wearables), a new
Stationery & office L1 (14 leaves), a new Fashion & accessories L1 (12
leaves, deliberately scoped to accessories not clothing — Blinkit doesn't
sell full apparel), and four new S5_authored occasions: `PC setup`, `School
stationery`, `Office supplies`, `Office wear essentials` — all four hit 100%
core-recall. See [[04-numbers#Catalog expansion — tech/PC setup, stationery, fashion (2026-07-30)]].

---

## O11 · Blinkit L3 coverage is a standing goal, not a finished job
**P2 — new 2026-07-31.** [[05-decisions#D16]] sets the standing goal that
the app should never answer "I don't recognise that category", and that
every L3 category Blinkit has should exist here. **The mechanism is
complete; the coverage is not.**

Done: category resolution (`phase10/category.py`), the widened live
fallback, and the honest refusal. Those three mean an unknown category now
gets a useful answer rather than a sales pitch, whatever the taxonomy
happens to contain.

Not done, and not completable under the current constraints: the catalogue
itself. The 47 leaves added on 2026-07-31 (apparel, kitchenware, books,
Automotive) are **authored from general knowledge of Indian
quick-commerce, not harvested** — scraping the live Blinkit catalogue stays
forbidden ([[START-HERE#Standing constraints]]), so there is no compliant
way to enumerate their real L3 list and diff against it.

*If revisited:* grow `build/data/taxonomy_seed.csv` and
`phase10/data/category_aliases.csv` from observed misses. Every browse that
falls through is already logged to `live_fallback_log` — that log is the
honest priority list, in preference to guessing which categories matter.

🚫 **Do not** close this by lowering `CATEGORY_TRIGRAM_FLOOR` to make more
things "resolve". Measured: `kichin`/`kitchen` scores 0.154, identical to
what an unrelated L1's alias scores. A floor low enough to catch the first
catches the second. Same lesson as [[05-decisions#D3]] and
[[05-decisions#D13]] — the fix is data, not a looser threshold.

---

## Things that look like bugs and are not

- **A sensitive item in the basket silences the suggestion with no
  explanation.** Deliberate — see [[05-decisions#D12]]. Most likely thing for a
  future change to "helpfully" fix.
- **Seeds 42 and 99 produce identical slots.** Chance, not a stuck seed.
- **`repeat_rate_60d` reads 0%.** Empty by construction; the plumbing is what
  is being demonstrated ([[05-decisions#D8]]).
- **`add snacks` refuses to resolve to a LEAF.** Correct — `snacks` is an L1
  word, not a leaf ([[05-decisions#D7]]). Since Phase 10 it does resolve to
  the Snacks & munchies *category*, which is not a weakening of D7 but the
  level D7 said it belonged to ([[05-decisions#D16]]).
- **NOTHING the assistant generates is added to the list automatically.**
  Deliberate since Phase 11 — occasion, category browse and the live AI
  fallback all propose a tick list and write only what is ticked
  ([[05-decisions#D17]]). A future change that "helpfully" adds them back
  fails `verify_phase11.py` check 1.
- **An unstocked category never gets a sales pivot.** Deliberate, and
  asserted by `verify_phase10.py`. The pivot persona being the catch-all for
  "I didn't understand" is what made the assistant read as having one
  product it wanted to sell.
