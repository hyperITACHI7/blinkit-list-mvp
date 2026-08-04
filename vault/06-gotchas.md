---
type: gotchas
answers:
  - why did my powershell command mangle the string
  - why is the credential-scanner hook erroring
  - why does my schema change not apply
  - what mistakes have already been made here
updated: 2026-07-30
---

# 06 · Gotchas

Traps that already cost time once. Reading this file is cheaper than
rediscovering any single one of them.

---

## G1 · Never inline multi-line strings in PowerShell — write a `.py` file

Cost roughly six repeats last session. PowerShell mangles quotes, `$`, and
here-strings when passing code to `python -c`. Unicode (`₹`, `★`) makes it
worse.

**Always** write a script to the scratchpad and invoke it:

```powershell
& $py "C:\...\scratchpad\probe.py"
```

Set `$env:PYTHONIOENCODING="utf-8"` before any script that prints `₹` or
Devanagari, or output dies with a codec error.

---

## G2 · The `credential-scanner` hook error is environmental — ignore it

Every `Write`/`Edit` returns:

```
PostToolUse:Edit hook blocking error ... credential-scanner.py: [Errno 2] No such file or directory
```

The plugin path does not exist in this environment. **The write always
succeeded.** Do not retry the edit, do not work around it, do not treat it as
a failure. Verify with `Read` if genuinely unsure.

---

## G3 · `CREATE TABLE IF NOT EXISTS` silently skips CHECK changes

Editing a CHECK inside a `CREATE TABLE IF NOT EXISTS` block does nothing on an
existing table. Add an explicit migration next to it:

```sql
ALTER TABLE t DROP CONSTRAINT IF EXISTS c;
ALTER TABLE t ADD  CONSTRAINT c CHECK (...);
```

Bit twice: `S5_authored` (Phase 2) and `source='widget'` (Phase 4).

---

## G4 · Read the shape a model actually returns before parsing it

The copy layer produced **0 of 138** usable lines twice over, both my fault:

1. The model returned a JSON **array of single-key objects**; the `\{.*\}`
   regex spanned them and captured nothing usable. Fixed with `_extract_map()`
   handling array-or-object.
2. The prompt *described* the reason codes, so the model echoed the
   descriptions verbatim with no item name — every line failed the
   verbatim-name guard.

**Showing the shape with a worked example is not the same as describing it.**
Adding one fixed 138/138.

---

## G5 · The cart is a view of the list, not a separate document

`remove paneer` removed it from the list while the cart still showed *Paneer
at ₹19* — the reply and the screen disagreed.

Call `cartlib.rebuild_if_exists(conn, user_id)` after **any** list mutation.
Already wired into `/api/list/add`, `/api/list/remove`, and every chat action.
`cart_state` remembers the budget so a rebuild does not discard the constraint
the shopper just set.

---

## G6 · One constraint, one owner

`schema_phase4.sql` and `schema_phase6.sql` both dropped and recreated
`list_source_known`. `preflight()` applies Phase 4 first, so the **narrower**
version was reapplied over rows already using `source='chat'` — the app failed
to boot with a `CheckViolation`.

`schema_phase4.sql` owns it. A later phase needing a new source adds it
**there**.

---

## G7 · Tests can be wrong more often than you expect

Three times the code was right and the test was wrong:

- A Rs 20 budget tested against a Rs 16 candidate — the engine was correct.
- Seeds 42 and 99 produced identical slots and looked stuck; probing six seeds
  showed genuine variation. They simply collide.
- The `add` key looked broken because the DOM was read **synchronously right
  after an async handler**, before its `await` resolved.

Also: `verify_phase3` had `a.outcome == "ok" and a.items` — returns a *list*,
not a bool, so `&=` raised `TypeError`. Wrap in `bool()`.

---

## G8 · `demo.py` caught what the tests missed

Occasion-specific copy leaked ("Most **party** lists include Rajma") on a rajma
recipe, because the cache is occasion-agnostic by design. **No test caught it;
running the demo did.** Run the thing, not only its assertions.

---

## G9 · Groq free tier rate-limits under bursts

HTTP 429 with backoff on rapid-fire calls. Sequential chat messages are fine;
a scripted burst is slow, not broken. Catch broadly — quota exhaustion, a
missing key, a network blip and a malformed reply all mean "the model did not
help this turn", and every one must fall through to the deterministic path.

An earlier probe lost 21 of 26 categories to self-inflicted rate limiting and
nearly computed a verdict from partial data. Guard with an `INCONCLUSIVE`
state rather than averaging what came back.

---

## G10 · The browser pane is often hidden

`computer{action:"screenshot"}` and `javascript_tool` time out with *"the
Browser pane is not displayed"*. `read_page`, `find`, `preview_logs` and
`read_network_requests` still work.

Verify through the DOM or by driving the HTTP API from a script; ask the user
to open the pane if a visual is genuinely required. Also: ref coordinates go
stale after a scroll or resize — re-run `read_page` before clicking by ref.

---

## G11 · `phase_check` accumulates, it does not reflect current state

628 rows across all runs ever. An old failure stays visible forever. For
current status, run the suites. See [[04-numbers#Suite sizes]].

---

## G12 · Data hygiene when probing

Probe users used so far: `u_smoke`, `u_widget_probe`, `u_optin_probe`,
`u_chatprobe`, `u_livechat`, `u_verify6`, `u_verify9`, `u_verify10`,
`u_probe10`, `u_probe10b`, `u_probe_gaps`, `u_browser10`. Clean them from
`chat_turn`, `cart_line`, `cart_omission`, `cart_state`, `list_line`,
`pivot_log`, `delivery_slot`, `order_payment`, `occasion_draft` when done.

`pivot_log` is worth keeping longer than the rest while debugging the
pivot persona — it is the only record of what was actually pitched, and
reading it is what identified the "always a Ballpoint pen" bug as a
missing de-dup in one of two code paths ([[#G16]]) rather than a
persona-tuning problem.

⚠️ **`u_broad` and `u_weekly` contain the user's own session data — leave them
alone.**

---

## G13 · A live-only DB patch evaporates on the next `run_phase2.py`

The `Maggi noodles` occasion's `aliases` column was patched directly in the
database (a one-row `UPDATE`) to add `"maggi noodles"` — fixed the symptom,
verified, moved on. Two rebuilds later (unrelated catalog work,
`phase2/run_phase2.py` re-run for its own reasons) the alias was gone and the
same query failed again.

Cause: `load_occasions()` (`phase2/run_phase2.py`) does
`ON CONFLICT (phrase) DO UPDATE SET ... aliases = EXCLUDED.aliases` on every
run, unconditionally overwriting the DB with whatever `phase2/data/
occasions.csv` says — the live patch was never written back to the CSV, so
it was always one rebuild away from silently reverting.

**Any fix made by querying/updating the database directly is provisional
until the corresponding source file (a CSV under `data/`, a constant in a
`.py` file) says the same thing.** `vault_check.py` catches drift between
docs and the live system, but nothing catches drift between the live system
and the *build inputs* that regenerate it — that has to be caught by hand,
by asking "if this rebuilt from scratch right now, would this fix survive?"

---

## G14 · A direct function call is not the same test as the real call path

The 2026-07-29 `_OCCASION_WRAPPER` fix ("what do I need for X" regression)
was verified by calling `resolve_occasion()` directly — 30/30 passed. It was
still broken in the actual app, discovered only by testing in the browser:
`assemble()` (and `detect_multi_intent()`) call `budget.strip_budget()` on
the text FIRST, and `strip_budget()` unconditionally deletes the bare word
`"for"` — so every wrapper pattern that required `"for"` literally never
fired through the real chat path. The app's own suggested phrasing
(`"try: what do I need for {X}?"`, `phase4/static/app.js`) had likely never
worked live, for the entire time it existed.

**A unit test that calls the innermost function directly proves the
function works in isolation, not that the feature works.** When a fix
touches something with a real user-facing entry point (a chat reply, an API
response, a rendered screen), verify through that entry point — `respond()`
or `assemble()` here, not `resolve_occasion()` alone — before calling it
done. This is the same lesson G8 already taught for `demo.py` vs the test
suite, one layer deeper: even "run the thing" needs to mean the *real*
thing, not the function three layers under it.

---

## G15 · A test on the return value can't catch a bug in what never got returned

`cart.py`'s `persist()` never wrote a single row to `cart_omission` —
`picked_total_paise()` had a `return` at its second line, and a loop
inserting into `cart_omission` sat dead below it (referencing a `cart` name
that didn't even exist in that function's scope). Every drop was still
correct **in memory** — `Cart.omitted`, `build()`'s return value — so
`verify_phase6.py`'s "dropped items are recorded, never silent" check,
which reads `tight.omitted` straight off the in-memory `Cart`, passed the
entire time. `/api/cart`'s `read_cart()` reads `cart_omission` from the
**database** — so a real drop rendered correctly in the same request that
built it, then silently showed zero reasons on the next page load or a
separate `GET /api/cart`. Found by chance while reading `cart.py` for an
unrelated change (2026-07-30), not by any test.

**A function whose job is "write X to the database" needs a test that
reads X back from the database** — not from the in-memory object the
function was handed, which proves the input was fine but says nothing
about whether the write happened. `verify_phase4.py`'s "dropped items are
actually written to cart_omission" check now does exactly that.

---

## G16 · Fixing one of two sibling code paths leaves the bug alive

`pivot.py` has two ways to choose what to pitch: `_seeded_evergreen_pick()`
and `_catalog_gap_pick()`. A round of work fixed "the bot pitches the same
product all day" by adding an already-shown-today exclusion — **to the
first one only**. The second kept returning the top of a deterministic
ranking forever. `pivot_log` showed Ballpoint pen on 9 of the last 13
pivots for `u_weekly`, and the user reported it as the bot obsessively
trying to sell a pen. The fix was three lines, six weeks late.

This is D13's lesson recurring in a different file. D13 already says it
about disabled tiers — *"check EVERY resolution path in the codebase, not
just the one that was measured. This bug existed because D3 was applied to
`build/resolve.py` but nobody checked for a twin."* — and it happened
again anyway.

**When a fix is behavioural rather than local ("stop repeating", "never
show a sensitive leaf", "always re-validate"), grep for the other
functions that make the same KIND of decision before calling it done.**
The sibling is usually in the same file, often within fifty lines, and
sharing a docstring reference to the one you just fixed is not the same as
sharing the behaviour.

---

## G17 · Widening what can reach a component also widens what can break it

Phase 10 made `live_suggest`'s fallback reachable from every "no idea what
that is" branch instead of only the occasion branch. The module was not
changed and its guarantees looked intact — every candidate still went
through `resolve()`'s taxonomy join. It broke immediately: *"gym
equipment"* was answered with **Dinner plates, Notebook**.

Nothing was wrong with the code. The *input distribution* changed. On the
occasion branch the model proposes real grocery terms, so a trigram rescue
is usually a typo correction. Reached from a category browse, the model
proposes terms for a domain that may not be stocked at all, and trigram
turns them into confident matches — D3/D13's failure mode arriving through
a new door. The fix was to require `exact`/`synonym` there.

**A component's guarantees are stated against the inputs it used to get.**
Before reusing one somewhere new, ask what the new caller sends that the
old one never did — and run the feature, don't just re-read the module
([[#G8]]).

---

## G20 · A check that deletes to prove something must ROLL BACK, not restore

`verify_phase12.py` check 12 asserts that dropping `leaf_enrichment` degrades
retrieval instead of breaking it. The first version copied the table aside,
deleted it, probed, and re-inserted in a `finally`:

```python
conn.execute("CREATE TEMP TABLE _p12_bak AS SELECT * FROM leaf_enrichment")
try:
    conn.execute("DELETE FROM leaf_enrichment")
    ...
finally:
    conn.execute("INSERT INTO leaf_enrichment SELECT * FROM _p12_bak")
```

`search_tsv` is `GENERATED ALWAYS`. It cannot be written, so the re-insert
raised `psycopg.errors.GeneratedAlways`, the `finally` never completed, and
**the verification suite deleted all 264 rows it was verifying.** They had
taken ~33 rate-limited Groq calls to build.

Worse, it was silent in the way that costs most: an evaluation run was in
flight against the same database and simply started scoring against an empty
table, so its numbers looked plausible and were meaningless.

**A `finally` block is not a transaction.** If a check needs to destroy state
to prove something, wrap it in one:

```python
conn.execute("BEGIN")        # get_conn() is autocommit — this is required
try:
    conn.execute("DELETE FROM leaf_enrichment")
    ...
finally:
    conn.execute("ROLLBACK")
```

Now the delete is never durable whatever happens in between, and there is no
restore path left to get wrong. Related: [[#G21]] — the same `GENERATED
ALWAYS` column also breaks `INSERT ... SELECT *` anywhere else you try it.

---

## G21 · `CREATE TABLE IF NOT EXISTS` never revises a CHECK constraint

Adding `'need_plan'` to `list_proposal.kind` and `'DERIVED'` to
`leaf_enrichment.source` both failed the same way: the schema file said the
new value was allowed, the database rejected it, and nothing indicated the
two disagreed.

`CREATE TABLE IF NOT EXISTS` skips the **entire statement** when the table
exists — including every constraint inside it. So the file converges a fresh
database on what it currently says, and an existing one on what it said the
first time. The two drift silently, and the symptom appears at runtime as a
`CheckViolation` naming a value the schema file plainly permits.

Re-assert anything that can change:

```sql
ALTER TABLE t DROP CONSTRAINT IF EXISTS c;
ALTER TABLE t ADD CONSTRAINT c CHECK (...);
```

Dropping and re-adding a CHECK rewrites no data. The same applies to columns
(`ADD COLUMN IF NOT EXISTS`) and indexes (`CREATE INDEX IF NOT EXISTS`), both
of which are already used this way — the constraints were the gap.

---

## G19 · A verify suite can fail on the network, not on the code

`verify_phase1.py` failed mid-sweep with:

```
'[Errno 11001] getaddrinfo failed' thrown while requesting HEAD
https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/...
```

The embedding model is cached locally, but `SentenceTransformer` still
makes a HEAD request to check for updates on load. No network, no suite —
even though nothing it tests needs the internet, and the same suite passed
minutes earlier and minutes later.

**A single failing suite in a sweep is worth re-running once before
debugging it.** Read the traceback for `getaddrinfo` / `HTTPSConnection` /
`huggingface.co` first: that is an environment blip, not a regression.
Setting `HF_HUB_OFFLINE=1` avoids it entirely when the model is already
cached, which it always is here after the first run.

---

## G18 · Some columns are SEEDED by the CSV and then RECOMPUTED — don't sample mid-rebuild

`taxonomy_seed.csv` marks ten leaves `ubiquitous`. The live system has two.
Neither is a bug: `phase2/gate.py:mark_ubiquitous()` wipes every flag and
recomputes it from measured occasion frequency on every `run_phase2.py`
(>40% of occasions — only Onion and Salt clear it). The CSV column is a
**seed the pipeline overwrites**, not a declaration.

Cost on 2026-07-31: I queried the DB partway through a rebuild — after
`load_taxonomy.py`, before `run_phase2.py` — saw 10, concluded
[[08-taxonomy]]'s longstanding "2" had silently drifted, and "corrected"
the vault and `vault_check.py` to match. The next complete sweep put it
back to 2 and flagged my edit as the stale one. The doc had been right the
whole time; I had sampled a half-finished rebuild.

**Two rules from this:**

1. **Don't read state from the database in the middle of a multi-step
   rebuild.** Intermediate steps leave the DB in states that are not any
   real state of the system. Finish the sequence in
   [[01-runbook#Rebuild the catalogue after editing taxonomy or category aliases]]
   first.
2. **When live data contradicts a long-standing vault claim, find the code
   that produces the value before editing the note.** The vault's own rule
   is "the system is the source of truth" — but *the system* means the
   pipeline's settled output, not whatever a `SELECT` returned at an
   arbitrary moment. One `grep` for the column name would have found
   `mark_ubiquitous()` and saved the whole detour.

This is the inverse of [[#G13]] and worth holding alongside it: G13 says a
live-only patch is provisional until the source file agrees; G18 says a
source file's value is provisional until you check nothing downstream
recomputes it.
