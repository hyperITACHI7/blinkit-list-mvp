# MVP build — Phase 0

Implements **Phase 0 — Foundations** from [phased_architectureMVP.md](../phased_architectureMVP.md) §4,
with every schema correction from [edgecaseMVP.md](../edgecaseMVP.md) §7 applied.

**Status: complete.** All exit criteria met 2026-07-27, 8/8 checks passing.

---

## Run

```powershell
cd MVP\build
..\..\"Discovery Engine"\phase0\.venv\Scripts\python.exe setup_db.py
..\..\"Discovery Engine"\phase0\.venv\Scripts\python.exe verify_phase0.py
```

Both are idempotent. `verify_phase0.py --no-groq` skips the network call.

## What this phase builds

| File | Purpose |
|---|---|
| `config.py` | Resolves the parent project's `.env`, DB URL, schema name, taxonomy version, model + temperature constants |
| `schema.sql` | The `leaf` / `product` / `leaf_embedding` DDL, plus `phase_check` |
| `db.py` | `get_conn()` with `search_path` pinned to `mvp` |
| `setup_db.py` | Creates the schema, ensures pgvector, applies the DDL |
| `verify_phase0.py` | Checks the three exit criteria and writes results to `mvp.phase_check` |
| `probe_hinglish.py` | Early read on the riskiest unknown (see Findings) |

## No new infrastructure

Per §4, Phase 0 stands up nothing new. It reuses:

- the **running Docker Postgres** (`discovery-engine-pg`, host port 5433) — a new `mvp` **schema** inside the existing `discovery_engine` database, not a new database
- the parent project's **`.env`** — one set of credentials, not a copy
- the parent's **`GroqClient`**, imported rather than duplicated, so there remains exactly one API key and one rate-limiter in the system (parent architecture §3.5)
- the parent's **venv**, which already has `sentence-transformers`, `psycopg`, `httpx`

`public` stays on the search path so the MVP can *read* the parent's mined corpus (needed later for source S4 and the Phase 5 accuracy sample). It never writes there.

## Schema — corrections applied

The DDL differs from the architecture document wherever `edgecaseMVP.md` supersedes it:

| Change | Why | Ref |
|---|---|---|
| `UNIQUE (l1, l2, leaf_name)` replaces `UNIQUE (leaf_name)` | Leaf identity is a **path**. "Dark chocolate" can exist under two parents; a bare name-unique silently drops the second | 1.1 |
| `product.leaf_id NOT NULL` | An orphan product is invisible to resolution, gap detection and every metric | 1.2 |
| `consideration_cost NOT NULL CHECK (1..5)` | It is a **divisor** in the §7.4 ranker — NULL or 0 gives a division error or an infinite score | 1.3 |
| `ubiquitous BOOLEAN` | Staple suppression. Without it every recipe suggests salt and the product is a "no bread in cart" machine | 2.3 |
| `servable BOOLEAN` | A leaf with zero products must never be named as a gap — it cannot be rendered | 1.8 |
| `typical_price_band_paise INT4RANGE` | OFF carries no reliable Indian retail price, so budget assembly runs on synthetic per-leaf bands | C3 |
| `product.price_provenance` separate from `provenance` | A real product with an invented price must not render a REAL badge over a fabricated number | C3 / 4.1 |
| `taxonomy_version` on `leaf` and `leaf_embedding` | A taxonomy change invalidates derived embeddings; stamping makes that detectable rather than silent | 6.4 |
| `UNIQUE (leaf_id, name, quantity)` on `product` | Natural key so loaders can `ON CONFLICT DO UPDATE`; pipelines get re-run constantly | 1.5 |

`verify_phase0.py` asserts these constraints exist. If one silently fails to apply, the defect it guards is back and nothing else would surface it.

## Exit criteria — results

Architecture §4 defines three. Two integration checks were added because the criteria imply but do not state them.

| Check | Result |
|---|---|
| Schema applied | 4 tables in `mvp` |
| Edge-case guards present | all 5 constraints |
| Leaf identity is a path | no single-column UNIQUE on `leaf` |
| Embedding model loads and encodes | `all-MiniLM-L6-v2`, dim 384 |
| **Vector round-trips through `VECTOR(384)`** | self-distance 0.0 — *added: the integration risk is the column, not the encoder* |
| Groq call at `temperature=0` | 51 tokens, reply `'Yellow.'` |
| Rate-limit headers parsed | `remaining_tokens=5936`, `remaining_requests=14399` |
| **`temperature=0` is deterministic** | identical replies on repeat — *added: this is the entire reason temperature is pinned* |

---

## Findings

### The AI core does not survive Hinglish — confirmed, not predicted

`edgecaseMVP.md` **C4** flagged this as the riskiest unknown: §7.1 sells `kothmir / dhaniya / coriander` resolving to one leaf as the proof that embeddings earn their place, while the parent project had already documented (`edge_case.md` 2.1.1) that English-only embeddings cannot be trusted on code-mixed text.

`probe_hinglish.py` measured it. It is worse than C4 assumed:

```
English<->English related   mean 0.75   (model works fine in its own language)
Hinglish<->English          mean 0.22
Unrelated controls          mean 0.17   (noise floor)

Separation above noise      +0.06
Hinglish pairs at or below the WORST unrelated control:  5 of 8
```

Individual pairs:

| Pair | Cosine | |
|---|---|---|
| `namak` / salt | 0.34 | best case |
| `chawal` / rice | 0.33 | |
| `kothmir` / coriander | 0.30 | the flagship example |
| `atta` / shampoo | **0.21** | ← *an unrelated control outscores five real pairs* |
| `jeera` / cumin | 0.20 | |
| `dhaniya` / coriander | 0.20 | |
| `doodh` / milk | 0.20 | |
| `haldi` / turmeric | 0.17 | ties the noise floor exactly |
| `atta` / wheat flour | **0.06** | below every control |

**This is not a weak signal. It is indistinguishable from noise.** The model scores 0.75 on English pairs, so it is not broken — it simply has no representation for transliterated Hindi. `atta`/`wheat flour` at 0.06 means it sees no relationship at all between the two most common words for the same product in an Indian grocery basket.

**Consequences, to be carried into Phase 1.0:**

1. **Embedding-only leaf resolution cannot ship.** The §7.1 claim must be softened in the report, exactly as C4 required.
2. **The `synonyms` column moves from fallback to primary mechanism** for Indian-language terms. It is already in the schema and GIN-indexed.
3. **Transliteration normalisation before embedding** (C4 layer 2) is now mandatory, not optional.
4. **Trigram matching (`pg_trgm`) should be evaluated as the primary resolver** with embeddings as the secondary — C4's stated fallback. Note it will not rescue `atta`/`wheat flour` either, since those share no characters; only the synonym table can.
5. **Phase 5 accuracy must be reported split by input class** (clean English / transliterated / code-mixed). A single aggregate would hide this completely — 5.2.

This is the correct outcome for a gate: it was cheap, it ran before anything was built on top of the assumption, and it turned a stated risk into a measured number.

---

---

# Phase 1 — the catalogue

**Status: complete**, 7/7 checks passing. Executed with the fallback the Phase 0
finding forced.

```powershell
python load_taxonomy.py          # 164 leaves
python load_off_products.py      # Tier A (real, rate-limited)
python gen_synthetic_products.py # Tier C (synthetic, brand-guarded)
python embed_leaves.py           # 164 vectors
python verify_phase1.py          # catalogue + resolution accuracy
```

## The fallback plan, and why it was needed

Phase 0 measured embedding similarity on transliterated Hindi at **0.22 against
a 0.17 noise floor**, with `atta`/`wheat flour` at **0.06**. Embedding-first
resolution — the §7.1 design — was therefore not viable. Phase 1 was rebuilt
around a **cascade** (`resolve.py`), cheapest and most certain first:

| Tier | Mechanism | Confidence | Purpose |
|---|---|---|---|
| 1 | Exact leaf name | 1.00 | The trivial case |
| 2 | **Synonym match** | 0.95 | **PRIMARY for Indian-language terms** |
| 2b | Synonym after transliteration folding | 0.90 | `kothmeer` → `kothmir` |
| 3 | Trigram (`pg_trgm`) | 0.55–0.90 | Typos: `maggi noodel` |
| 4 | Embedding cosine | 0.50–0.80 | English paraphrase only |
| 5 | Unresolved | — | Honest failure, never a wrong guess |

The consequence for Phase 1's *data*: the synonym column stopped being
decoration and became the load-bearing asset. The 164-leaf taxonomy ships
**292 synonyms**, and the Hinglish terms are hand-authored because no free
source supplies them reliably. `pg_trgm` was added to `setup_db.py` for tier 3.

## Coverage gate — what actually happened

The §5.6 gate did **not** complete cleanly, and the reason is worth recording.

1. First run fired ~5 req/s. OFF throttled it; **21 of 26 categories failed**.
   The probe would still have printed a confident verdict from a fifth of the
   data — so an `INCONCLUSIVE` guard was added: a verdict computed from partial
   data is worse than no verdict.
2. The probe's own warm-up used an *unfiltered* search, which OFF rejects with
   503 as too expensive. That alone nearly forced the whole catalogue to Tier C
   on a false negative — **my bug, not OFF being down.**
3. Re-runs with correct pacing were then blocked by the throttle the first run
   had already earned. The background job was killed rather than left backing
   off for hours.

**Salvaged rather than discarded:** the first probe had legitimately fetched 3
product samples per successful category. `load_off_products.py --cached`
recovers those 13 real products instead of re-requesting from a rate-limited
API.

**Verdict: TIER_C_PRIMARY by circumstance.** Architecture §5.6 anticipated this
exact branch — *"thin coverage → invert: Tier C becomes primary, and the
honesty badging carries more weight."*

| Tier | Products | Share |
|---|---|---|
| `REAL_OFF` — real Indian products, real brands (Amul, Haldiram's, Balaji, Milky Mist, Vijay) | 13 | 2.6% |
| `SYNTHETIC_LLM` — generic, brand-guarded | 483 | 97.4% |
| **Total** | **496** across 164/164 leaves | |

The 5 categories that did resolve all had ≥20 Indian products (milks 205,
yogurts 149, salty-snacks 446, rice 60, legumes 220), so **real coverage
exists** — this build simply could not harvest it politely within the session.
Re-running `load_off_products.py` later will fill it in; the loader is cached
and resumable by design.

## Tier C guards — C5 implemented, not assumed

`edgecaseMVP.md` C5 showed the architecture's stated safety mechanism (an
`INNER JOIN` against `leaf`) is a **no-op** for gap-fill, since the prompt
supplies the leaf. Two guards that actually bind replaced it:

1. **Brand deny-list** — 50 tokens harvested from the real OFF import plus
   known Indian FMCG names. **3 generations were rejected** for containing a
   real brand. The guard is not theoretical; it fired.
2. **Generic naming** — `"<descriptor> <leaf> — <size>"`, never an invented
   brand, so the tier boundary is visible in the product name itself.

Prices are synthetic for **every** product including the real ones (C3), seeded
per leaf so re-runs reproduce. `verify_phase1.py` asserts zero products claim
`price_provenance='REAL'`.

## Resolution accuracy — and its limits

| Input class | Score |
|---|---|
| Clean English | 10/10 (100%) |
| **Transliterated Hindi** | **15/15 (100%)** |
| Code-mixed / typo'd | 8/8 (100%) |
| Must-not-resolve | 3/3 (100%) |

Reported split by class, never as one number (`edgecaseMVP.md` 5.2).

**Two honest qualifications:**

- **This is not a held-out set.** The transliterated cases test synonyms I
  authored in the same session. It proves the *cascade wires up correctly*; it
  does **not** prove coverage of Hinglish the taxonomy hasn't seen. The real
  measurement remains §9's plan: ~100 product strings mined from the existing
  9,957-mention corpus, hand-labelled. That is genuinely independent and is
  still owed.
- **The embedding tier fired zero times.** Match paths were `exact=16,
  synonym=16, trigram=1, unresolved=3`. On this set embeddings contributed
  *nothing* — every success came from the deterministic tiers. That is
  consistent with Phase 0 and is further evidence the §7.1 "AI core" framing
  needs rewriting: the resolver's intelligence lives in a hand-built synonym
  table and trigram matching, not in the model.

---

## Next

**Phase 1 follow-ups** (not blocking Phase 2):

- Re-run `load_off_products.py` when OFF's throttle clears, to lift real
  coverage above 2.6%
- Build the independent resolution test set from the mined corpus (§9)

**Phase 2** — the knowledge layer (occasion → leaf). Note that C1's
threshold-gated matcher and C2's source-independence rule must be implemented
there, and `resolve.py` already supplies the matcher they need.

Original Phase 1.0 gates, for reference:

1. **OFF coverage check** (§5.6) — download the Open Food Facts export, filter to India, count products landing in target leaves. Good coverage → Tier A is the spine; thin → Tier C becomes primary.
2. **Hinglish resolution gate** (C4) — the formal version of the probe above, against a real leaf table. Given the result here, plan for the fallback rather than hoping.

Then the **gating spike** (§10.0): hand-build 30 leaves and 5 dishes, run `required_leaves EXCEPT (cart ∪ history)` by hand, and check whether the gaps returned are non-obvious (hing, kasuri methi) rather than obvious (salt, oil).
