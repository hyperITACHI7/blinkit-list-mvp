# MVP Phase 3 — the engine

Implements **§7** of [phased_architectureMVP.md](../phased_architectureMVP.md),
with every correction from [edgecaseMVP.md](../edgecaseMVP.md) §3 applied.

**Status: complete, 26/26 checks passing.**

```powershell
cd MVP\phase3
..\..\"Discovery Engine"\phase0\.venv\Scripts\python.exe run_phase3.py
..\..\"Discovery Engine"\phase0\.venv\Scripts\python.exe verify_phase3.py
..\..\"Discovery Engine"\phase0\.venv\Scripts\python.exe demo.py       # see it run
```

Separate folder, shared system: imports Phase 1's `config`, `db` and
`resolve.py`, and Phase 2's `occasion_leaf`.

---

## The public surface

```python
resolve_occasion(conn, text, embedder) -> OccasionMatch | None
assemble(conn, user_id, text, embedder) -> Assembly
```

`Assembly.outcome` is one of five states, because a naive API would collapse
them all into "no suggestion" and the UI must say five different sentences:

| outcome | means |
|---|---|
| `ok` | list built (a suggestion may still be absent — see `suggestion_blocked`) |
| `unserved` | occasion known but below the core-recall bar (§6.7) |
| `unresolved` | no occasion matched |
| `ask_budget` | budget intent detected, amount unparseable (3.4) |
| `abstained` | reserved; abstention surfaces via `suggestion_blocked` so the list still renders |

`suggestion_blocked` similarly distinguishes `no_gaps`, `nothing_affordable`,
`breadth_quota`, `sensitive_leaf_in_cart` and `no_priced_candidates`.

---

## Three tables §7 did not mention

§7 specifies the engine as a pure function and names no tables. Three are
required anyway, each because an edge case showed the spec was unimplementable
as written.

| Table | Why | Ref |
|---|---|---|
| `suggestion_log` | The breadth quota is a **stateful** rule inside a function specified as stateless. Without per-user suggestion history it cannot be implemented at all. Doubles as the source for §9's adjacency distribution — one write, two uses | 3.3 |
| `nudge_copy` | Keyed `(leaf_id, reason_code, **leaf_name_hash**)`. The spec's two-part key would let a renamed leaf keep stale copy whose verbatim-name validation had *already passed* — nothing would catch it | 3.5 |
| `abstention_log` | §7.2's silence is user-facing. The engineering still needs the record, or a deny-list that stopped working would be invisible | 7.2 |

Plus `persona` / `persona_history` for synthetic users (6.5).

---

## Corrections implemented, and proof each fires

Every row below is asserted by `verify_phase3.py`. A guard nobody has seen
trigger is a guard you do not have.

| # | Correction | Evidence |
|---|---|---|
| **3.1** | All-zero scores → **absence**, not an arbitrary row | 14 candidates at zero headroom → `blocked='nothing_affordable'` |
| **3.2** | The user's own list joins cart and history as an exclusion set | Adding *Candles* to the list moved the suggestion to *Cola* |
| **3.3** | Breadth quota via `suggestion_log` | 2 same-parent suggestions in 6 emissions (k=2/m=5) |
| **3.4** | Deterministic budget parser; **asks, never infers** | 6/6 exact; `2 kg atta` is not read as Rs 2; `party budget hmm` → `ask_budget` |
| **3.5** | Cache keyed on `leaf_name_hash` | 0 rows whose leaf was renamed since generation |
| **3.6** | Empty state reads as success | Owning every rajma leaf → *"Looks like you've got everything for this."* |
| **3.7** | Multi-intent declared, never merged | *"I've built the birthday party list — add weekly groceries separately."* |
| **3.9** | Deny-list is **two-sided** — trigger *and* candidate | 0 sensitive leaves ever emitted |
| **3.10** | Cold start survives | Empty history → ranks on strength alone, no crash |
| **2.3** | Staples never suggested | 0 ubiquitous emitted; *Onion, Salt* suppressed |
| **2.4** | Occasion aliases | `bday party` → Birthday party |
| **2.5** | Sensitive **occasions**, not just leaves | `someone unwell` → unserved, silently |
| **6.5** | Adversarial personas | 3 × 3 inputs, no crashes |
| **6.7** | Unservable fails visibly | `house party` → *"I don't have a good list for that yet."* |
| **7.2** | Abstains silently, list still renders | All-sensitive history → 14 items, no suggestion, nothing said about why |

---

## Two defects I introduced, and how they were caught

Recording these because *how* a bug surfaced is as informative as the fix.

### 1. A bad test, not a bad engine

The first `3.1` check used a **Rs 20 budget against a Rs 16 candidate** and
failed. The engine was right — Rs 16 genuinely fits Rs 20. The test was wrong.

Rewritten to call `rank_suggestion` directly with `headroom_paise=0`, which
isolates the guard from budget parsing, plus an integration check using a
budget verified to be below the cheapest gap. Sharpening a test to make
it pass would have been the wrong move; the test was measuring the wrong thing.

### 2. Occasion-specific copy leaking across occasions — found by the demo, not the tests

`verify_phase3.py` passed 26/26 while the engine was emitting:

> *"Most party lists include **Rajma**."* — on a rajma recipe
> *"**Basmati rice** is commonly served at special occasions."* — on a weekly shop

The cache is keyed `(leaf_id, reason_code)`, deliberately occasion-agnostic, so
one line is reused for a dish, a weekly shop and a party alike. Party-framed
copy therefore appeared on non-party occasions. Exactly the *"first tap on the
off switch — not creepiness, stupidity"* failure the design brief warns about.

**No test caught it. Running `demo.py` and reading the output did.**

Fixed in two places, because Design Goal 6 is structural safety over instructed
safety:

1. The prompt requires occasion-neutral wording.
2. `validate()` **rejects** copy containing party/celebration/festive/birthday/
   guest words — enforced regardless of what the prompt said.

Audit after regeneration: **0 occasion leaks, 0 digit leaks, 0 missing names**
across 138 rows.

---

## The copy layer: 0 → 138 was my prompt, not the model

The first run produced **0 of 138** lines from Groq and fell back to templates
for everything. Two causes, both mine:

1. The model returned a **JSON array of single-key objects**; the `\{.*\}` regex
   spanned the array elements and yielded invalid JSON. The parser now tries
   `[...]` before `{...}` and merges.
2. More importantly, the prompt merely *described* what each reason code meant.
   The model echoed those descriptions back verbatim — *"it is commonly needed
   for this kind of occasion"* — with no item name, so every line correctly
   failed the verbatim-name guard.

Adding a worked example fixed it: **138/138 from Groq**. Showing the shape is
not the same as describing it.

**Honest caveat on what that's worth.** With neutrality enforced, the model
converges on near-template output — *"Most lists like this include X"* /
*"You've not tried X yet."* The LLM is genuinely generating these, but the
result is close to what the two templates would have produced. This is
consistent with the rest of the build: the intelligence lives in the
deterministic layers, and the model is doing bounded phrasing.

---

## Where the model is, and is not

| Stage | Mechanism |
|---|---|
| Leaf resolution | Phase 1 cascade — synonym/trigram first, **embedding last** |
| Occasion resolution | exact → alias → embedding, threshold-gated |
| Deny-list | SQL `WHERE`, before any inference |
| Gap detection | set difference |
| Ranking | arithmetic (`strength × novelty × affordability ÷ cost`) |
| **Copy** | **Groq — offline, cached, structurally validated** |

Page loads never call Groq. The model never chooses *what* is suggested, only
how one already-decided line is phrased.

---

## Ranking, and the anti-inflation guard

```
score = strength × novelty_bonus × affordability ÷ consideration_cost
```

`novelty_bonus` (×1.6 for an untouched parent) turns §8.3's cross-parent
crossing measure from something audited after the fact into something
**enforced by construction**. `affordability` is binary by design: the
discovery item comes out of budget *headroom*, never out of the stated budget.

---

## Files

| File | Purpose |
|---|---|
| `schema_phase3.sql` | The three tables §7 omitted, with the reason cited inline |
| `p3config.py` | Thresholds, quota, sys.path link to Phases 1–2 |
| `budget.py` | 3.4 parser. Runnable standalone to see its cases |
| `engine.py` | `resolve_occasion`, `assemble`, deny-list, gaps, ranking |
| `copy_layer.py` | §7.5, offline + cached + structurally validated |
| `personas.py` | 6 synthetic personas, **3 adversarial** |
| `run_phase3.py` | Schema → personas → copy cache |
| `verify_phase3.py` | 26 checks, each mapped to a numbered edge case |
| `demo.py` | End-to-end. **Run this — it caught what the tests missed** |

---

## Next

**Phase 4 — surfaces.** The engine is ready; `Assembly` carries everything a
surface needs, including *why* it is empty when it is.

Two things carry forward:

1. **Render all five `outcome` states and all five `suggestion_blocked`
   reasons.** Collapsing them into "no suggestion" throws away the design.
2. The 251-pair review queue in [TODO.md](../TODO.md) is still outstanding —
   only `auto_accept` rows feed the engine today.
