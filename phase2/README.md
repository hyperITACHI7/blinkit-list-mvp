# MVP Phase 2 — the knowledge layer

Implements **§6** of [phased_architectureMVP.md](../phased_architectureMVP.md),
with the corrections from [edgecaseMVP.md](../edgecaseMVP.md) applied.

**Status: complete, 8/8 checks passing — with one part of the design falsified
and one capability deliberately not shipped.** Both are recorded below rather
than smoothed over.

```powershell
cd MVP\phase2
..\..\"Discovery Engine"\phase0\.venv\Scripts\python.exe run_phase2.py
..\..\"Discovery Engine"\phase0\.venv\Scripts\python.exe verify_phase2.py
..\..\"Discovery Engine"\phase0\.venv\Scripts\python.exe diagnose.py   # why events failed
```

Separate folder, but not a separate system: it imports Phase 1's `config`,
`db` and — critically — `resolve.py`, which already **is** the threshold-gated
matcher C1 requires. Re-implementing it here would mean two resolvers drifting.

---

## Headline result

| | Servable | Core-item recall |
|---|---|---|
| **Dishes** | **18/18** | 100% on every single one |
| Events | 0/9 | 0–50% |
| Situations | 0/5 | 0–67% |

**18 servable occasions** — §12's open decision #4 recommended "fifteen
occasions with verified core-recall over sixty with unverified coverage."
That is met, entirely from dishes.

---

## What worked: S1 is decisively validated

§6.3 claimed *"S1 is the reason this works — for dishes the mapping is already
written down."* Measured: **184/184 ingredient terms resolved, 18/18 dishes at
100% core recall.** No exceptions.

The mechanism is a join, not a judgement, which is why it does not degrade.

### The S1 licence gate (edgecaseMVP.md 2.1, a P0)

The architecture proposed *"public Indian-recipe datasets."* Most such datasets
are themselves scraped from commercial recipe sites and are **not
redistributable** — using one would contradict Design Goal 2, the same
principle that ruled out scraping the live catalogue.

**Resolution:** the ingredient lists in `data/recipes.csv` are **authored
directly**, not imported. Ingredient lists for classic dishes are common
culinary knowledge rather than creative expression, and 18 of them cost an
hour. The file states this at the top; the source is recorded honestly as
authored, never as an imported corpus.

---

## What failed: events and situations are not servable

Every event and situation fell below the 75% core-recall bar. `diagnose.py`
shows why, and it is **not** the gate being too strict:

```
Core items NOT accepted, by cause:
  "no votes"  — 24 of 30    <- nothing proposed them at all
  "review"    —  6 of 30    <- proposed once, queued for a human
```

*House party* needed cola, potato chips, paper napkins, disposable cups.
S2 proposed items for it — just **not those**. There is no ground-truth source
for events the way recipes are ground truth for dishes, and a single LLM pass
does not reliably produce the obviously-required items.

**This is §6.7's defence working exactly as designed.** *"Missing the candles
kills credibility permanently"* — the core-recall check caught the
incompleteness **before** anything shipped, and those 14 occasions are marked
`servable = FALSE`. The input box will say *"I don't have a good list for that
yet"* rather than returning a partial birthday list.

### What I did not do

Two shortcuts were available and both were refused:

- **Lower `CORE_RECALL_BAR`.** It would have manufactured a pass without
  improving a single list.
- **Edit `data/core_items.csv` to match what the pipeline found.** The core
  items were written *before* the pipeline ran, precisely so they could not be
  tuned to flatter the result.

The thresholds actually in force are printed by `verify_phase2.py` on every run
so the outcome stays reproducible.

### What would fix it

Events need a second **independent** ground-truth source. A second LLM pass
would not count — C2 exists to stop exactly that kind of self-agreement. Real
options: retailer "shop the occasion" category pages, or ~30 minutes of human
authoring per occasion. Authoring 14 event lists is a defensible use of the
half-day §6.7 budgets for review.

---

## The design assumption that was falsified

§6.5 predicted the review queue would be *"a minority of the total,"* and said
to **log the actual proportion and recalibrate rather than trust the estimate.**

Logged, over two identical runs:

```
562 votes -> 482 pairs
  auto_accept  221  (46%)
  review       253  (52%)   <- the majority, not the minority
  rejected       8  ( 2%)
```

**The assumption is wrong.** The queue is the majority. The cause is
structural: S2 proposes broadly, and a single non-S1 source below the
confidence threshold is queued by design. For dishes it does not matter — S1
carries them alone. For events it is the whole problem.

This does not change any threshold; it changes what the effort estimate should
have said. Recorded in `gate_run` on every run.

---

## Corrections implemented, and proof they fire

| Correction | Implementation | Evidence it is live |
|---|---|---|
| **C1** — the fuzzy fallback had no distance threshold, so every hallucination resolved to its nearest leaf and became a legitimate-looking vote | All four sources route through `resolve.py`, which refuses below its floors and reports `match_kind` | `match_kind` recorded on all 562 votes: `exact=222, embedding=222, trigram=85, synonym=33` |
| **C2** — S3 and the resolver's fuzzy fallback are the same signal, counted as two independent sources | `gate.effective_sources()` collapses S3 with any embedding-resolved vote for the same pair | **10 pairs** had `n_effective < n_sources` |
| **2.3** — staple suppression | Leaf in >40% of occasions flagged `ubiquitous`, excluded from suggestions | **Onion, Salt** suppressed — without this every recipe suggests salt |
| **2.4** — occasion aliases | `occasion.aliases[]` + embedding; "bday party" resolves | 32 occasions carry aliases |
| **2.5** — sensitive *occasions*, not just leaves | `occasion.sensitive`; "someone unwell" flagged | 1 sensitive occasion |
| **H18** — sensitive leaves never suggested | Rejected in the gate regardless of vote count | **0** sensitive leaves accepted |

---

## Schema

Four tables in the same `mvp` schema, plus `gate_run` for the recalibration log:

- `occasion` — + `aliases`, `sensitive`, `servable` (all beyond the architecture's spec)
- `occasion_source_vote` — + `match_kind` (C1). Never deleted, so thresholds can be re-tuned without re-fetching
- `occasion_leaf` — + `n_effective` (C2), `reason`. A `human_confirmed` status is never silently overwritten by a re-run
- `occasion_core_item` — the §6.7 verification set
- `gate_run` — the auto-accept proportion, per run

---

## Files

| File | Purpose |
|---|---|
| `schema_phase2.sql` | DDL with corrections cited inline |
| `p2config.py` | Thresholds, and the sys.path link to Phase 1 |
| `sources.py` | S1–S4. Every proposal goes through one choke point, `cast_vote()` |
| `gate.py` | The agreement gate, C2's independence rule, staple suppression |
| `run_phase2.py` | Orchestrator. `--no-s2`, `--gate-only` |
| `diagnose.py` | Why an occasion failed — votes and gate outcome by kind |
| `verify_phase2.py` | 8 checks; asserts the corrections actually fire |
| `data/occasions.csv` | 32 occasions with aliases |
| `data/recipes.csv` | S1, authored — see the licence note at the top of the file |
| `data/core_items.csv` | §6.7 check, written before the pipeline ran |

---

## Next

**Phase 3 — the engine.** `occasion_leaf` is populated and gap detection can
read it. Two things carry forward:

1. Gap detection must filter on `occasion.servable` **and** `leaf.ubiquitous`,
   or it will offer salt for everything and serve half-built event lists.
2. The 253-pair review queue is real work that has not been done. Until it is,
   only `auto_accept` rows should be treated as knowledge.
