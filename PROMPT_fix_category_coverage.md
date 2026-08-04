# Prompt: fix category coverage (recipes + non-food occasions)

Paste everything below this line into a fresh agent session, or read it
yourself before touching code. It is self-contained — you should not need to
ask the user anything to get oriented, only to confirm scope on the one part
that is genuinely a product decision (marked below).

---

## 0. Orient yourself first — do not re-derive what is already written down

This project keeps an agent-facing knowledge base at
**`MVP/vault/START-HERE.md`**. Read that file first. It has a routing table
that sends you to exactly one file per kind of question (schema, interfaces,
measured numbers, past decisions, known traps, open work, taxonomy). Every
number in it is asserted against the live database and code by
`MVP/vault/vault_check.py`, which you can run to confirm the vault still
matches reality:

```powershell
# run from MVP\vault\ — use the ABSOLUTE interpreter path, not a relative one;
# every script in this codebase that touches sibling folders assumes it, and a
# relative "..\Discovery Engine\..." breaks the moment you cd anywhere else
& "C:\Users\anshs\OneDrive\Documents\BhibeChoding\GraduationProject\Discovery Engine\phase0\.venv\Scripts\python.exe" vault_check.py
```

If you want the Obsidian graph view, open **`MVP/` as the vault root**, not
`MVP/vault/` — the vault links to `TODO.md` and the phase READMEs by filename,
and only resolve if the root is one level up. This is explained in
`vault/START-HERE.md` under "Opening this in Obsidian." You do not need
Obsidian to do this task — the files are plain markdown, readable directly —
but if you do open it, use that root.

Two files you specifically need before starting:

- **`vault/07-open.md`**, item **O8** — the finding that motivated this
  prompt, already written up with evidence.
- **`TODO.md`**, the entry titled *"OPEN — the occasion resolver silently
  substitutes the wrong dish"* at the very top — same finding, longer form,
  with the exact reproduction transcript.

Do not skip these and re-investigate from scratch. The facts below are already
verified; re-deriving them wastes the exact kind of effort this vault exists
to save.

---

## 1. What is actually broken — three separate problems, not one

The user's complaint was: *"most categories other than groceries are not well
recognised — it fails to make a good list for a recipe, it fails to
understand what I'll need for my workstation."* That sentence describes
**three structurally different bugs**, and they need three different fixes.
Do not treat this as one "improve recognition" task — if you do, you will
almost certainly fix the wrong one first, or paper over the most dangerous one
with a threshold tweak.

### 1A. THE DANGEROUS ONE — the occasion resolver silently returns the wrong dish

This is not a coverage gap. It is a **correctness bug**: the app answers
*confidently and specifically wrong*, which is worse than admitting it does
not know.

**Mechanism.** `phase3/engine.py`, function `resolve_occasion()` (around line
95), has its own embedding-fallback tier:

```python
if embedder is not None:
    vec = embedder.encode(q, normalize_embeddings=True)
    ...
    if row and float(row[6]) >= 0.55:
        return OccasionMatch(*row[:6], confidence=round(float(row[6]), 3),
                             match_kind="embedding")
```

This is a **second, separate copy** of the same idea that already lives in
`build/resolve.py` for product resolution — same embedding model, same
approximate threshold — but it is a bare literal `0.55`, not the shared
`EMBED_FLOOR` constant, even though this exact file already does
`from resolve import normalise, resolve` two lines above. Phase 5 measured
that this failure mode is real for products (embedding tier: 22% precision,
and — critically — the *correct* matches score *lower* than the *wrong* ones,
so no threshold cleanly separates them) and disabled it there
(`build/resolve.py`, `ENABLE_EMBEDDING_TIER = False`; see
`vault/05-decisions.md` §D3). **That finding was never applied to the second
copy in `engine.py`.** This prompt exists because nobody checked whether
"the embedding tier" meant *every* embedding tier in the codebase, or just the
one that got measured.

**Reproduced, through the real chat endpoint, not a synthetic unit test:**

```
> what do I need for matar paneer
  For that you'll want Paneer, Spinach, Fresh cream, Garam masala, Garlic,
  Ginger and 6 more. I've put them on your list — say "build my cart" when
  you're ready. Most lists like this include Paneer.
```

That is **Palak paneer's** ingredient list (`Spinach` is the tell — matar
paneer uses peas, not spinach), returned via `embedding 0.681`, with no
indication anything was substituted.

```
> what do I need for kadhai paneer
  [same shape of reply] -> Shahi paneer's list, embedding 0.788
```

```python
# direct engine call, bypassing the chat layer
resolve_occasion(conn, "biryani rice", embedder=emb)
# -> OccasionMatch(canonical_name='Jeera rice', match_kind='embedding',
#                   confidence=0.684)
```

**It is also inconsistent**, which matters as much as the wrongness itself:
`what do I need for biryani rice` through the *full chat pipeline* (Groq
intent classification first, differently-normalised query second) returns an
honest `"I don't have a list for that yet."` — the same underlying phrase
either fails honestly or fails silently-wrong depending on exact wording and
which code path touches it first. A user cannot learn to trust either outcome
consistently.

**Why this matters more than the coverage gaps below:** the whole point of
this project's C1 correction (taxonomy join as a structural hallucination
filter) and Design Goal 6 (structural safety over instructed safety) is that
the app should never assert something nobody said. This bug does exactly
that, on the one resolution path — occasion matching — that was never
subjected to either discipline. Phase 5 already proved the pattern; this is
applying a known fix to a twin nobody looked at.

**What to do:**

1. Reproduce it yourself first (commands above) so you are working from a
   measurement, not a memory of this document.
2. Decide, the same way Phase 5 decided for products: either (a) disable this
   embedding tier the same way (`ENABLE_EMBEDDING_TIER`-style flag, or simply
   remove the fallback block and let unmatched phrases return `None`
   honestly), or (b) keep it but gate it much harder — and **prove the gate
   works** before shipping it. Do not just raise `0.55` to `0.7` or `0.8` and
   call it fixed: Phase 5 already showed for the *product* twin of this bug
   that correct matches can score *lower* than wrong ones, so a naive
   threshold raise is not guaranteed to separate them here either. Measure.
3. If you disable it (the recommended default, matching the existing
   precedent), state what capability is given up — the same way `TODO.md`'s
   Phase 5 entry records *"the embedding tier was correctly resolving `mother
   dairy paneer`... a real capability was traded away, not merely a bug
   removed."* Check whether disabling this tier breaks any *currently
   passing* alias/phrase match for the 18 servable dishes before you ship it
   — run `phase3/verify_phase3.py` and re-check.
4. **There is currently zero measured accuracy number for occasion
   resolution at all** — Phase 5 measured *leaf* resolution only (see
   `vault/04-numbers.md`). `vault/07-open.md` item O5 documents this same
   *kind* of gap for intent classification (also unmeasured); occasion
   resolution is a third, separate unmeasured path — do not conflate the
   three or assume fixing one covers another. Whatever you ship, build the
   equivalent of Phase 5's gold set
   for occasions: mine real phrases (not from the `occasion` table itself —
   that is the exact circularity trap `vault/05-decisions.md` §D11 already
   documents and guards against for leaf resolution; use the same
   independent-selection discipline here), hand-label the correct occasion or
   "no correct occasion exists," and report accuracy split by whether the
   phrase names a servable dish, an unservable one, or nothing real. Store it
   the way Phase 5 stored `resolution_eval`/`metric_run`, with a
   `claim_strength` column, so this is never quoted as stronger evidence than
   it is.

### 1B. Recipes that simply are not in the occasion table

Separate from 1A: even with 1A fixed, `khichdi`, `biryani`, `idli`, `dosa`
and most home-cooked dishes will still fail, **honestly**, because they have
zero rows in `occasion` / `occasion_leaf` at all — not a resolution failure,
a knowledge gap. Currently verified:

- **32 occasions total**: 18 dish (all 18 servable), 9 event (2 servable), 5
  situation (0 servable). See `vault/08-taxonomy.md` for the exact list.
- The 12 unservable event/situation occasions were already diagnosed in
  `vault/07-open.md` item O3: they fail the 75% core-recall bar because
  events have no ground-truth source the way recipes have real recipe data —
  *"24 of 30 missing core items had no votes at all."* Two of them (`Birthday
  party`, `Weekly groceries`) were fixed by hand-authoring ingredient lists
  in `phase2/data/event_lists.csv` (source `S5_authored`), and both then hit
  100% recall — proof the mechanism works when given real data, not proof it
  is broken.

**What to do — this is the well-trodden path, not a new mechanism:**

1. To add more *dishes* (khichdi, biryani, idli, dosa, ...): they go through
   the same pipeline the 18 existing ones used — `phase2/sources.py`'s
   `run_s1` (real recipe sources), `run_s2` (LLM), `run_s3` (embedding),
   `run_s4` (corpus), scored by `phase2/gate.py`'s agreement logic, checked
   against `phase2/data/core_items.csv`'s recall bar. Add seed rows, re-run
   `phase2/run_phase2.py`, then `phase2/verify_phase2.py`.
2. To add more *events/situations* that keep failing recall the way the
   original 12 did: author their core ingredient lists by hand into
   `phase2/data/event_lists.csv` (`S5_authored`), the same as was already
   proven necessary and sufficient for Birthday party and Weekly groceries.
   `S5_authored` auto-accepts on its own (it is a stated requirement, not
   inferred), so this is the fast, honest path for occasions that genuinely
   have no scrapable ground truth.
3. 🚫 **Do not** lower `CORE_RECALL_BAR` or edit `core_items.csv` to match
   whatever the pipeline happens to find. `vault/07-open.md` O3 is explicit
   about why: those core-item lists were written *before* the pipeline ran,
   specifically so they could not be tuned to flatter the result. If you
   change that file, the recall check stops measuring anything.
4. After adding occasions, they need `phase4/app.py`'s ghost-text example
   list only if you want them demoed via the UI hint chips (`4.4` in
   `phase4/README.md` — ghost examples must be occasions that actually
   resolve, or the first thing a new user tries fails).

### 1C. Non-food domains ("workstation," "office setup") — this is a catalog gap, not a recognition gap

This is qualitatively different from 1A and 1B, and materially bigger scope.
Confirm this is in scope with the user before starting it — see the
checkpoint at the end of this section.

**Verified:** the entire product taxonomy (`leaf` table, 164 rows across 14
L1 categories) has **zero** entries for anything related to a workstation,
office, or study setup. There is no "desk," "chair," "monitor," "notebook,"
"pen," "stationery," "furniture," or "lamp" leaf or synonym anywhere in the
catalog. The only non-consumable, non-food L1 category that exists at all is
**"Electronics accessories"** with 5 leaves total: `Earphones`, `Memory
card`, `Phone charger`, `Power bank`, `USB cable` — phone accessories, not
desk/office equipment.

This means "workstation" fails **correctly and honestly** right now
(`resolve_occasion` returns `None`, the bot says *"I don't have a list for
that yet"*) — there is no bug to fix here, only missing breadth. You cannot
fix this by authoring an occasion (1B's approach), because an occasion's core
items must point at *leaves that exist*, and none do. **You would be adding a
new domain to the product taxonomy itself**, before any occasion can
reference it:

1. A new L1 category (e.g. "Stationery & office," "Study & work") in
   `build/data/taxonomy_seed.csv`, following the existing file's shape
   (leaf_name, L1, L2, synonyms, consideration_cost, sensitive, ubiquitous).
2. New leaves under it: desk, chair, monitor/laptop stand, notebook, pens,
   sticky notes, desk lamp, extension cable/power strip, etc. — whatever set
   a "workstation setup" occasion would actually need as core items.
3. Re-run `build/embed_leaves.py` so the new leaves get embeddings (needed
   even with the occasion embedding tier disabled — leaf-level embeddings
   still back the *product* resolver's tier 4, and are queried by
   `/api/search` via `similarity()` regardless).
4. New synthetic products for the new leaves via
   `build/gen_synthetic_products.py`, since Open Food Facts (the only real
   product source, per `vault/05-decisions.md` §D6) is a *food*-facts
   database and will never have desk lamps. These will be `SYNTHETIC_LLM`
   provenance like the other 483 non-real products — badge them the same way,
   nothing new to invent there.
5. Only then author a "Work from home setup" / "New workstation" occasion (an
   `event` or `situation`, per 1B's process) whose core items are the leaves
   you just added.
6. Add the new L1 to the storefront's category rail and chips
   (`phase4/app.py`'s `/api/storefront` and `/api/category/<l1>/leaves`
   endpoints already generalise over `leaf.l1` with no hardcoding, so a new
   L1 should appear automatically once seeded — verify this rather than
   assuming it, and check `phase4/verify_phase4.py` still passes).

**Checkpoint — ask the user before doing this part specifically.** 1A is an
unambiguous bug fix. 1B is filling a known, already-scoped gap with an
existing mechanism. **1C is a scope decision** — it adds a whole new product
domain outside the "quick-commerce groceries" frame the rest of this project
was built around, and it is the most expensive of the three by a wide margin
(new taxonomy + new products + new occasion, vs. a threshold fix or a CSV
row). Confirm the user actually wants "workstation" (and which other non-food
occasions, if any) in scope before spending the effort — do not assume it
from this one example.

---

## 2. Priority order

1. **1A first, always.** It is live, it is wrong, and it is cheap relative to
   the other two — this is a bug fix in one function, not new content.
2. **1B next**, for recipes the user actually cares about. Ask which specific
   dishes they want if the list isn't obvious (khichdi/biryani/idli/dosa are
   reasonable defaults given the complaint, but don't guess a long list
   nobody asked for).
3. **1C only after the checkpoint above is confirmed.**

Do not let 1C block 1A or 1B — they are independent and 1A especially should
ship on its own.

---

## 3. Definition of done

For **1A**:
- The chosen fix (disable, or gate-and-measure) is implemented and the
  specific reproduction cases in this document (`matar paneer`, `kadhai
  paneer`, `biryani rice`) either resolve correctly, or honestly return "I
  don't have a list for that yet" — never a *different, wrong* dish.
- A measured accuracy figure for occasion resolution exists, stored with a
  `claim_strength`, the same discipline Phase 5 used for leaf resolution.
  "It looks better now" is not sufficient; you need a before/after number the
  way `TODO.md`'s Phase 5 entry has one.
- `phase3/verify_phase3.py` and every other phase's `verify_phaseN.py` still
  pass. Run the full sweep, not just the phase you touched:
  ```powershell
  # Run from MVP\. $py MUST be absolute — the loop below cd's into each phase
  # folder in turn, and a relative "..\Discovery Engine\..." path resolves
  # against whatever the CURRENT folder is at call time, not against MVP\,
  # so it silently breaks after the first Set-Location. Tested working form:
  $py = "C:\Users\anshs\OneDrive\Documents\BhibeChoding\GraduationProject\Discovery Engine\phase0\.venv\Scripts\python.exe"
  $base = (Get-Location).Path
  foreach ($d in @(@("build","verify_phase1.py"),@("phase2","verify_phase2.py"),
                   @("phase3","verify_phase3.py"),@("phase4","verify_phase4.py"),
                   @("phase5","verify_phase5.py"),@("phase6","verify_phase6.py"))) {
    Set-Location "$base\$($d[0])"
    & $py $d[1]
  }
  Set-Location $base
  ```

For **1B**:
- The specific dishes/occasions agreed with the user resolve, are marked
  `servable`, and pass the same core-recall bar every other servable
  occasion passes — not a lowered one.
- `phase2/verify_phase2.py` passes.

For **1C** (only if undertaken):
- New leaves exist, have embeddings, have synthetic products with correct
  provenance badges, and are reachable from the storefront UI without any
  hardcoded exception.
- `build/verify_phase1.py` and `phase4/verify_phase4.py` pass.

**For all of the above, before you consider the work finished:**
- Update the vault: `vault/07-open.md` (close or update O8), `vault/04-numbers.md`
  (any new measured figures, with correct claim strength), `vault/08-taxonomy.md`
  (if 1B or 1C changed what's servable or added an L1), and `vault/05-decisions.md`
  (a new `D`-numbered entry recording what you decided for 1A and why, in the
  same style as the existing D1–D12 entries — this is exactly the kind of
  decision that cost evidence to reach and should not need re-deriving next
  time).
- Update `TODO.md`: move the open item at the top into the "resolved" style
  used for the Phase 5 escalation right below it (before/after table, what
  was traded away if anything, what's still not taken).
- Re-run `vault/vault_check.py` and confirm it reports every claim verified.
  If it reports anything stale, fix the *note*, not the checker — the running
  system is the source of truth, per the checker's own header comment.

---

## 4. Things already tried and rejected in this project — do not repeat them

Pulled forward from `vault/06-gotchas.md` and `vault/05-decisions.md` so you
don't rediscover them the hard way:

- **Don't mine a resolution test set by searching the thing you're testing
  for its own vocabulary.** Selects for what already works; the resulting
  accuracy number is high by construction and means nothing. See
  `vault/05-decisions.md` §D11 for how Phase 5 avoided this for leaf
  resolution — apply the same discipline for any occasion-resolution test set
  you build in 1A.
- **Don't lower a recall/accuracy bar to make a check pass.** `CORE_RECALL_BAR`
  and `core_items.csv` were deliberately written before the pipeline ran so
  they could not be tuned to the result (`vault/07-open.md` O3).
- **Don't assume "the embedding tier" means all of them.** This entire prompt
  exists because that assumption was wrong once already. If you add or touch
  any other resolution path in this codebase, check whether it has its own
  copy of a fuzzy-matching fallback before assuming a fix elsewhere covers it.
- **A test that fails might mean the test is wrong, not the code** — three
  separate times in this project the code was right and the test was wrong
  (`vault/06-gotchas.md` G7). Don't reflexively "fix" a check that starts
  failing after your change without first confirming which side is actually
  wrong.
- **Run the actual thing, not just its test suite, before calling it done.**
  `vault/06-gotchas.md` G8: a real leakage bug in the copy layer was caught by
  running `phase3/demo.py`, not by any automated test. Talk to the chat
  endpoint with the exact phrases in this document before you trust a green
  test suite.
