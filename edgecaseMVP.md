# MVP — Edge Cases & Architecture Corrections

**Companion to:** [problem_statementMVP.md](problem_statementMVP.md) · [phased_architectureMVP.md](phased_architectureMVP.md)
**Prepared:** 2026-07-27

The architecture document describes the happy path. This one catalogues where it breaks.

Each entry follows **scenario → why it matters → handling**, and carries a status:

| Status | Meaning |
|---|---|
| ✅ **RESOLVED** | A real defect was found in the architecture. The fix is specified here and **supersedes** the architecture document |
| 🔨 **GUARD** | Not a design flaw, but code must handle it explicitly. Build-time checklist item |
| 📋 **DOCUMENTED** | Known limitation. Goes in the report's limitations section rather than being engineered away |

Priorities: **(P0)** must be handled before the pipeline can be trusted at all · **(P1)** before results are shown to anyone · **(P2)** worth recording, not worth engineering.

---

## 0. Architecture corrections — read this first

Five defects in `phased_architectureMVP.md` that materially change the design. Everything else in this document is ordinary edge-case handling; these are corrections.

| # | Defect | Severity |
|---|---|---|
| **C1** | The hallucination filter does not filter hallucinations | **P0 — breaks the central safety claim** |
| **C2** | The agreement gate double-counts one signal as two independent sources | **P0 — inflates auto-accept confidence** |
| **C3** | The budget feature has no price source | **P0 — a headline feature has no data** |
| **C4** | The AI core's flagship example is a documented failure mode of the chosen model | **P0 — contradicts prior project knowledge** |
| **C5** | Tier C gap-fill's stated safety mechanism is a no-op | **P1 — different guard needed** |

---

### C1 (P0) ✅ RESOLVED — The taxonomy join does not reject hallucinations

**Scenario.** §6.4 claims *"a model that invents 'Premium Party Sparkle Mix' produces zero rows."* It does not. The resolution SQL is:

```sql
WHERE l.leaf_name = :proposed
   OR :proposed = ANY(l.synonyms)
   OR l.leaf_id = (SELECT leaf_id FROM leaf_embedding
                   ORDER BY vec <=> :proposed_vec LIMIT 1);   -- no threshold
```

The third clause has **no distance threshold**. `ORDER BY … LIMIT 1` always returns exactly one leaf, however semantically distant. Every hallucination resolves to its nearest neighbour and becomes a legitimate-looking vote.

**Why it matters.** This is the single mechanism the architecture relies on to make LLM generation safe without human review (Design Goal 6, §6.4, §5.4 step 4). As written, it converts hallucinations into *silent* wrong answers — worse than loud ones, because nothing flags them. Every downstream confidence claim inherits the error.

**Handling.** Threshold-gate the fallback, make it strictly weaker than exact matching, and record *how* each vote resolved:

```sql
-- resolve_proposal(:proposed, :proposed_vec)
WITH exact AS (
    SELECT l.leaf_id, 1.0::real AS conf, 'exact'::text AS match_kind
    FROM leaf l
    WHERE lower(l.leaf_name) = lower(:proposed)
       OR EXISTS (SELECT 1 FROM unnest(l.synonyms) s
                  WHERE lower(s) = lower(:proposed))
),
fuzzy AS (
    SELECT e.leaf_id,
           (1 - (e.vec <=> :proposed_vec))::real AS conf,
           'fuzzy'::text AS match_kind
    FROM leaf_embedding e
    WHERE (e.vec <=> :proposed_vec) < :max_cosine_distance   -- HARD GATE
    ORDER BY e.vec <=> :proposed_vec
    LIMIT 1
)
SELECT * FROM exact
UNION ALL
SELECT * FROM fuzzy WHERE NOT EXISTS (SELECT 1 FROM exact);
```

Schema change — `occasion_source_vote` gains `match_kind TEXT NOT NULL CHECK (match_kind IN ('exact','fuzzy'))`.

`:max_cosine_distance` is a tuned hyperparameter, not a guess. Calibrate it in the gold-set pass (§6.5): feed 20 deliberate nonsense strings ("Premium Party Sparkle Mix", "Ultra Fresh Zing Pods") and set the threshold so **all 20 resolve to nothing.** Log the rejection rate on every run; a sudden drop means the threshold has drifted or the taxonomy has changed.

---

### C2 (P0) ✅ RESOLVED — S3 and the fuzzy fallback are the same signal counted twice

**Scenario.** The agreement gate auto-accepts any pair with ≥2 independent sources. But S3 *is* embedding association, and after C1 the fuzzy fallback *also* resolves by embedding. So a pair proposed by S2 (LLM) that only resolved via fuzzy match, plus a vote from S3, counts as two sources — when both votes derive from the same vector space and the same model.

**Why it matters.** The entire manual-effort saving rests on "two independent sources agreeing" meaning something. Correlated votes make the auto-accept band look confident while being one signal wearing two hats. This is exactly the failure the parent project caught in its own triangulation logic (`edge_case.md` 1.4 — one voice counted as two sources).

**Handling.** Independence is computed, not assumed:

```
effective_sources = distinct(vote.source) MINUS correlated collapses

-- collapse rule: a fuzzy-resolved vote and an S3_embed vote for the
-- same (occasion, leaf) count as ONE source, never two.
```

Concretely, in the gate:

```
n_eff = count(distinct source) 
        - (1 if S3_embed present AND any other vote has match_kind='fuzzy' else 0)

n_eff >= 2                                  -> AUTO_ACCEPT
n_eff == 1 and source = S1_recipe           -> AUTO_ACCEPT
n_eff == 1 and match_kind = 'exact'
             and embedding sim >= HI        -> AUTO_ACCEPT
otherwise                                   -> REVIEW_QUEUE
```

**Also add a fourth-source sanity rule:** S4 (corpus co-occurrence) draws on the same 9,957-mention corpus that OFF category co-membership does not — but if S4 is implemented over OFF categories *and* S3 embeds OFF category strings, they correlate too. Pick one substrate for S4 and record it, or drop S4 (it is first on the cut list anyway).

---

### C3 (P0) ✅ RESOLVED — The budget feature has no price source

**Scenario.** Occasion + budget assembly ("birthday party, ₹1500") is a headline feature of the problem statement §6.3, and the constrained-optimisation framing is explicitly what earns user acceptance. The architecture's catalogue plan sources products from Open Food Facts — which is a **food-facts** database (ingredients, nutrition, labels), not a retail catalogue. It does not carry Indian retail prices in any reliable way.

**Why it matters.** `product.price_paise` will be NULL for essentially the whole Tier A catalogue. The budget constraint — the mechanism that makes the assembled list defensible — has no data behind it. This is a hard dependency failure that the architecture did not name.

**Handling.** Accept it and be explicit rather than papering over it:

1. **All prices are synthetic.** Generate plausible price bands per leaf (not per product) from public MRP ranges, stored in `leaf.typical_price_band_paise int4range`, then jitter deterministically per product from a fixed seed.
2. **Prices carry their own provenance flag**, separate from the product's. A *real* OFF product with a *synthetic* price must not render a REAL badge over an invented number:
   ```sql
   ALTER TABLE product ADD COLUMN price_provenance TEXT NOT NULL DEFAULT 'SYNTHETIC'
       CHECK (price_provenance IN ('REAL','SYNTHETIC'));
   ```
3. **The UI states it once, plainly:** *"Prices are illustrative."* Not buried in a legend.
4. **The budget mechanism is still demonstrable** — constrained assembly against synthetic prices proves the *algorithm*, which is what the demo is for. What it cannot prove is real affordability. Say that in the limitations section.

**Do not** attempt to source real prices by scraping a retailer — that reintroduces the compliance problem §5.2 rejected, for a cosmetic gain.

---

### C4 (P0) ✅ RESOLVED — The flagship resolution example is a known failure mode

**Scenario.** §7.1 presents `kothmir` / `dhaniya` / `coriander` → one leaf as the proof that embeddings earn their place. The chosen model is `all-MiniLM-L6-v2`, which is English-trained. The parent project's own `edge_case.md` **2.1.1 (P0)** already documented this exact problem: *"the keyword library and sentiment tools are English-only; code-mixed text can silently fail… the embedding model's expected input distribution."* Its `phase2/nlp/gate.py` routes all code-mixed text straight to the LLM precisely because local embeddings could not be trusted on it.

**Why it matters.** The MVP's single strongest AI claim is built on a case the parent project already proved does not work with this model — and Hinglish/transliterated input is not an edge case in Indian quick commerce, it is the median input. If `kothmir` fails to resolve, the list feature fails, and §9's headline metric measures a failure.

**Handling — three layers, in order:**

1. **Measure before claiming.** Phase 1.0 gains a second gate: encode 30 Hinglish/transliterated product strings and check whether they land on the right leaf. **This is a go/no-go on the resolution approach, not a nice-to-have.**
2. **Transliteration normalisation before embedding.** Cheap, deterministic, no model: fold common Devanagari→Latin transliteration variants (`kothmir`/`kothmeer`/`kotmir`) via a rule table, and strip vowel-length variation before encoding. Costs nothing and catches a large share.
3. **The `synonyms` column is the designed fallback, not an admission of failure.** Seed it from OFF's own multilingual product-name fields where available — real, free, and not manual.

**If the Phase 1.0 check fails:** resolution falls back to fuzzy string matching (trigram similarity, `pg_trgm`) as the primary and embeddings as the secondary. That is a weaker AI story and it must be reported honestly rather than hidden — but a working weak mechanism beats a broken strong one.

**Revision to §9:** leaf-resolution accuracy must be reported **split by input type** — clean English, transliterated, and code-mixed. A single aggregate number would hide exactly the failure that matters.

---

### C5 (P1) ✅ RESOLVED — Tier C's "join filter" filters nothing

**Scenario.** §5.4 step 4 says gap-fill output is protected because it is `INNER JOIN`ed against `leaf`. But the prompt *supplies* the leaf — the model is asked for products *within* a named leaf. The join is trivially satisfied by construction and rejects nothing.

**Why it matters.** The real Tier C risks are not unmatched leaves. They are (a) **invented products attributed to real brands** — a trademark and honesty problem, and (b) invented prices, already handled by C3.

**Handling.** Replace the no-op join with two guards that actually bind:

1. **Brand deny-list.** Extract the distinct brand list from the OFF import. Any Tier C product whose name contains a known real brand token is **rejected**, not reviewed:
   ```sql
   -- reject if a synthetic product name collides with any real brand
   SELECT 1 FROM off_brand b
   WHERE :synthetic_name ILIKE '%' || b.brand || '%';
   ```
2. **Generic-form requirement.** Tier C products are named generically by template — `"{leaf_name} — {size}"` (e.g. *"AA Alkaline Battery — 4 pack"*) — never with an invented brand. This makes the tier boundary self-evident in the product name itself, reinforcing the SVG-tile decision in §5.5.

---

## 1. Catalogue edge cases (Phase 1)

| # | Scenario | Why it matters | Handling | Status |
|---|---|---|---|---|
| **1.1 (P0)** | `leaf_name TEXT UNIQUE` rejects legitimate duplicates — "Dark chocolate" can exist under both *Snacks → Chocolate* and *Gifting → Confectionery* | A schema constraint silently blocks real taxonomy shapes; the loader fails or the second leaf is dropped | Change to `UNIQUE (l1, l2, leaf_name)`. Leaf identity is a path, not a name | ✅ **RESOLVED** |
| **1.2 (P0)** | `product.leaf_id` has no `NOT NULL` | An orphan product is invisible to resolution, gap detection and every metric — it exists but can never be found | `leaf_id INT NOT NULL REFERENCES leaf(leaf_id)` | ✅ **RESOLVED** |
| **1.3 (P0)** | `consideration_cost` is used as a **divisor** in §7.4's ranker but has no `NOT NULL` or range check | A NULL or 0 produces a division error or an infinite score, silently promoting one leaf above all others | `consideration_cost SMALLINT NOT NULL DEFAULT 1 CHECK (consideration_cost BETWEEN 1 AND 5)` | ✅ **RESOLVED** |
| **1.4 (P0)** | OFF category → L1/L2/L3 mapping (§5.4 step 2) is written as one pipeline line, but OFF uses a large, multilingual, crowd-maintained tag hierarchy that does not align with a Blinkit-shaped tree | This is the same class of problem as §6 (mapping one vocabulary onto another) and is badly under-estimated at "one script" | Reuse the §6 machinery: treat OFF tags as proposals, resolve via C1's threshold-gated matcher, auto-accept exact/high-confidence, queue the rest. **Add 0.5–1 day to Phase 1** | ✅ **RESOLVED** |
| **1.5 (P1)** | Re-running any loader duplicates rows — no `ON CONFLICT` anywhere in the pipeline | Pipelines get re-run constantly during development; duplicate leaves corrupt every count and every embedding lookup | Every loader is idempotent: natural key + `ON CONFLICT … DO UPDATE`. Leaves key on `(l1,l2,leaf_name)`; products on `(leaf_id, name, quantity)` | 🔨 **GUARD** |
| **1.6 (P1)** | OFF image URLs are remote, may 404, and rate-limit under load | Broken images across the demo read as a broken product | Fetch once, cache locally, fall back to the SVG tile on failure. Never hot-link at render time | 🔨 **GUARD** |
| **1.7 (P1)** | OFF contains products that are real but absurd for a 10-minute delivery demo (obscure imports, discontinued lines, single-language European SKUs) | Catalogue credibility dies on the first "why is this here?" | Filter on an India-relevance signal (country tag, brand list, language) and cap products per leaf at ~10, ranked by data completeness | 🔨 **GUARD** |
| **1.8 (P1)** | Some leaves end up with **zero** products after filtering | Gap detection can name a leaf the catalogue cannot show, producing a dead end | A leaf with zero products is `servable = FALSE` and is excluded from gap candidates. Never suggest what cannot be rendered | ✅ **RESOLVED** |
| **1.9 (P2)** | OFF data quality is uneven — missing quantities, wrong categories, junk names | Cosmetic noise in the demo | Rank by completeness, prefer rows with brand + quantity + image, document as a known limitation | 📋 **DOCUMENTED** |
| **1.10 (P2)** | ODbL requires attribution and share-alike on derived databases | A licence obligation, not a risk to the build | Attribution line in the UI footer and the report. Keep the derived table's licence status recorded | 📋 **DOCUMENTED** |

---

## 2. Knowledge-layer edge cases (Phase 2)

| # | Scenario | Why it matters | Handling | Status |
|---|---|---|---|---|
| **2.1 (P0)** | Recipe corpus licensing. §6.3 says "open Indian-recipe datasets" — many public recipe datasets are themselves scraped from commercial sites and are not redistributable | Design Goal 2 is compliance-first. Building the highest-accuracy source on an unlicensed dataset contradicts the reason live scraping was rejected in §5.2 | **Licence check is a gate, not a formality.** Verify the licence before ingesting; if it forbids redistribution, use it to *derive* mappings without republishing the source rows, and record that decision. If no clean source exists, S1 degrades to S2+S3 and the accuracy claim must be softened | ✅ **RESOLVED** |
| **2.2 (P0)** | Recipe ingredients are far more granular than leaves — "1 tsp cumin seeds", "2 medium onions, finely chopped" | Naive matching produces garbage or misses; quantity and preparation text pollute the string | Normalise before resolution: strip quantities, units and preparation clauses via a rule pass, then resolve the residual noun phrase through C1's matcher. Log the strip rate — a low rate means the parser is failing silently | 🔨 **GUARD** |
| **2.3 (P0)** | A dish's ingredient list is dominated by **pantry staples** — salt, oil, water, turmeric | Every recipe suggests salt. This is precisely the *"no bread in cart"* failure the gating spike (§10.0) exists to detect, and it would make every suggestion useless | **Staple suppression:** compute each leaf's occasion-frequency across the whole corpus. A leaf appearing in >40% of occasions is flagged `ubiquitous = TRUE` and is excluded from gap *suggestions* (though it may still appear in the list). Threshold tuned on the gold set | ✅ **RESOLVED** |
| **2.4 (P0)** | The user types an occasion phrase that does not exist in `occasion` — "bday party", "b'day", "kids birthday" | `occasion.phrase` is `UNIQUE` with no alias mechanism. §7's `assemble(occasion, …)` assumes resolution already happened, but nothing performs it | Occasions need the same treatment leaves got: an `aliases TEXT[]` column plus embedding resolution against `occasion.embedding`, threshold-gated exactly as C1. Below threshold → *"I don't have a good list for that yet"* | ✅ **RESOLVED** |
| **2.5 (P0)** | A sensitive *occasion* — "period pain", "hangover", "pregnancy test" | §7.2's deny-list operates on **leaves in the cart**. A sensitive occasion phrase never touches a cart leaf, so the guard never fires. The H18 protection has a hole | Add `occasion.sensitive BOOLEAN NOT NULL DEFAULT FALSE`. A sensitive occasion returns results but **emits no gap suggestion at all**, silently. Also: any occasion whose accepted leaf set intersects a sensitive leaf inherits the flag | ✅ **RESOLVED** |
| **2.6 (P1)** | An occasion is culturally specific and the LLM's prior is wrong — proposing a Western birthday kit for an Indian context, or missing Diwali essentials entirely | Silent cultural mismatch is worse than absence; it reads as a product that does not know its users | S1 (recipe corpora, Indian) and S4 (the project's own Indian corpus) are the cultural counterweights. **Any occasion whose accepted set derives >70% from S2 alone is flagged for review**, regardless of source count | ✅ **RESOLVED** |
| **2.7 (P1)** | Gold set is small and unevenly spread across occasions — some occasions get zero labelled pairs | A threshold tuned on well-covered occasions silently miscalibrates the rest. Directly parallel to parent `edge_case.md` 3.1 | Report gold-set precision **per occasion kind** (dish / event / situation), not just in aggregate. Flag occasion kinds with insufficient coverage as untuned | 🔨 **GUARD** |
| **2.8 (P1)** | The review queue turns out to be most of the pairs, not a minority | The entire manual-effort saving evaporates and Phase 2 balloons into days of spreadsheet work | Measured on run one. If the queue exceeds ~150 pairs: raise the fuzzy threshold, cut S4, and reduce the occasion count to 15 (§12 recommendation) rather than grinding through it | 🔨 **GUARD** |
| **2.9 (P1)** | Two occasions are near-duplicates — "birthday party" and "birthday celebration" — with different accepted sets | Inconsistent answers to what a user experiences as the same question | Deduplicate at ingest by embedding similarity; merge above a threshold, keeping the union of votes and the higher `strength` | 🔨 **GUARD** |
| **2.10 (P2)** | Seasonal or regional occasions drift — "monsoon essentials" means different things in Mumbai and Delhi | Reduces relevance; not detectable without user data | Documented. Regional variation is out of scope for a single-catchment demo | 📋 **DOCUMENTED** |

---

## 3. Engine edge cases (Phase 3)

| # | Scenario | Why it matters | Handling | Status |
|---|---|---|---|---|
| **3.1 (P0)** | §7.4's `affordability` is a binary multiplier. If nothing fits the remaining headroom, **every** candidate scores 0 | An all-zero score set has no defined winner. Naive `ORDER BY score DESC LIMIT 1` returns an arbitrary row — surfacing an item the user cannot afford | Explicit: if `max(score) = 0`, **return no suggestion.** Absence is a valid, designed output of the ranker, not an error state | ✅ **RESOLVED** |
| **3.2 (P0)** | Gap detection excludes cart and history but **not the user's own list** | The system suggests an item the user already wrote down themselves — the most obviously broken output possible | Add `AND ol.leaf_id <> ALL(:list_leaf_ids)` to §7.3's query. The list is a first-class exclusion set alongside cart and history | ✅ **RESOLVED** |
| **3.3 (P0)** | The breadth quota ("at most *k* of every *m* suggestions may share an already-bought parent") requires per-user suggestion history — which exists in no table | A stateless ranker cannot enforce a stateful quota. As specified the rule cannot be implemented | New table: `suggestion_log(user_id, leaf_id, parent_l1, shown_at, accepted BOOLEAN)`. The quota reads the trailing *m* rows. This table doubles as the source for §9's adjacency distribution — one write, two uses | ✅ **RESOLVED** |
| **3.4 (P0)** | Budget parsing — "₹1500", "1500", "1.5k", "under 2000", "around 2k", or no budget at all | The constrained-optimisation framing collapses if the constraint is misparsed. Silently reading "1.5k" as 1 is catastrophic and invisible | Deterministic regex parser with an explicit no-budget path. **Parse failure asks rather than guesses:** *"What's your budget for this?"* Never infer a number | ✅ **RESOLVED** |
| **3.5 (P1)** | The copy cache is keyed `(leaf_id, reason_code)`, but a leaf can be renamed or re-parented after copy was generated | Cached copy contains a stale leaf name — and the validator that required a verbatim name match already passed, so nothing catches it | Key the cache on `(leaf_id, reason_code, leaf_name_hash)`. Renaming a leaf orphans its cached copy, which regenerates on the next offline pass | ✅ **RESOLVED** |
| **3.6 (P1)** | Occasion resolves, but the user already has **every** leaf in the accepted set | Zero gaps. The card has nothing to say and must not fabricate something | Explicit empty state: *"Looks like you've got everything for this."* This is a success, and it should read like one | ✅ **RESOLVED** |
| **3.7 (P1)** | Multi-intent input — "birthday party and the weekly groceries" | One occasion_id cannot represent two intents; the assembled list is a confused merge | v1 resolves the **highest-confidence single occasion** and says so: *"I've built the birthday list — add groceries separately."* Multi-intent is a documented v2 boundary | ✅ **RESOLVED** |
| **3.8 (P1)** | Leaf resolution returns a confident match that is simply wrong — "butter chicken" → *Butter* | A wrong-but-confident resolution is the worst failure class: it looks like it worked | Multi-word inputs resolve against a phrase index before a token index. Any resolution where the input has >1 token and the matched leaf name is a strict substring of it is **demoted to REVIEW**, never auto-accepted | ✅ **RESOLVED** |
| **3.9 (P1)** | Deny-list is checked against cart leaves, but the *suggestion* itself could be sensitive if the deny-list is incomplete | A missed sensitive leaf produces exactly the outcome H18 warns about | Two-sided check: sensitive leaves are excluded both as *triggers* (cart contains one → abstain) and as *candidates* (never suggested). §7.3 already does the latter; make both explicit in one function | 🔨 **GUARD** |
| **3.10 (P2)** | Cold start — a brand-new user has no history, so every leaf is "new" | Novelty bonus becomes meaningless; everything scores identically | Fall back to `strength` ordering alone until history exists. Documented behaviour, not a bug | 📋 **DOCUMENTED** |

---

## 4. Surface & demo edge cases (Phase 4)

| # | Scenario | Why it matters | Handling | Status |
|---|---|---|---|---|
| **4.1 (P0)** | A real OFF product renders a REAL badge next to a synthetic price | The honesty apparatus actively misleads — worse than no badge, because it certifies something false | Per C3, badge product provenance and price provenance **separately**. A real product with an illustrative price says so | ✅ **RESOLVED** |
| **4.2 (P0)** | The demo's reseed / "Break it" control is not deterministic | An evaluator cannot reproduce what they saw, and the "nothing is cherry-picked" claim becomes unverifiable | Seeded RNG with the seed displayed on screen. Same seed → same output, every time | ✅ **RESOLVED** |
| **4.3 (P1)** | User types an occasion the system genuinely cannot serve | Silent failure or a fabricated partial list — the exact credibility-killer §6.7 identifies | Explicit unserved state: *"I don't have a good list for that yet."* Log the phrase — the unserved log is a real finding about vocabulary coverage and belongs in the report | ✅ **RESOLVED** |
| **4.4 (P1)** | Nobody discovers that the box accepts sentences | The highest-risk assumption in the problem statement (§9.1 #1) with zero supporting evidence | Ghost text rotating real examples, plus chips below the box. **Intercept the failing keyword query:** when a set-word ("snacks") returns a large undifferentiated result set, offer *"or tell me what it's for"* — teach at the moment keyword search visibly fails | ✅ **RESOLVED** |
| **4.5 (P1)** | The gap suggestion is trivially obvious — "no bread in cart" | The Outsider's warning: *"That's the first tap on the off switch — not creepiness, stupidity."* Rarity does not protect you if the rare one is dumb | The `ubiquitous` flag from 2.3 is the mechanism. Also enforce a minimum `strength` floor for anything shown as a suggestion | ✅ **RESOLVED** |
| **4.6 (P2)** | Long lists overflow the layout; long leaf names break tiles | Cosmetic | Truncate with title attribute; `overflow-x: auto` on any wide container | 🔨 **GUARD** |

---

## 5. Instrumentation edge cases (Phase 5)

| # | Scenario | Why it matters | Handling | Status |
|---|---|---|---|---|
| **5.1 (P0)** | §9 proposes mining ~100 real product strings from the 9,957-mention corpus — but that corpus is **complaints**, which mention specific products sparsely. Q3 yielded only ~8 usable item lists from 21 responses | The headline AI metric may have no test set. Discovering this after building the pipeline wastes the measurement | **Count the available strings before designing the metric around them.** If fewer than ~60 real strings exist, supplement with deterministic perturbations of OFF product names (typos, transliterations) — and report the two sub-samples **separately**, since perturbed strings are synthetic and a weaker claim | ✅ **RESOLVED** |
| **5.2 (P0)** | Leaf-resolution accuracy reported as one aggregate number | Hides the C4 failure mode entirely — strong English performance masks total Hinglish failure | Report split by input class: clean English / transliterated / code-mixed. **The split is the finding**, not a caveat | ✅ **RESOLVED** |
| **5.3 (P1)** | Illumination rate is presented as consideration coverage | Rendered ≠ considered. Overclaiming here undermines an otherwise honest metric | Label it precisely: an **upper bound** on consideration coverage. Never-rendered implies never-considered; the converse does not hold | ✅ **RESOLVED** |
| **5.4 (P1)** | Adjacency distribution is claimed as "immune to synthetic contamination" — but it depends on which leaves are *unbought*, which comes from the synthetic persona generator | Half of a "tier 1 real" metric is actually synthetic | Restate honestly: the *engine's* suggestion mix is real; the *baseline it is measured against* is synthetic. Report as "real mechanism, synthetic population" | ✅ **RESOLVED** |
| **5.5 (P2)** | A 240-leaf catalogue makes cross-L2 adjacency look better than a 1,000-leaf one would, because siblings are semantically further apart | Systematically flatters the anti-inflation metric | Report catalogue size alongside the metric so the comparison is interpretable | 📋 **DOCUMENTED** |

---

## 6. Operational & cross-cutting

| # | Scenario | Why it matters | Handling | Status |
|---|---|---|---|---|
| **6.1 (P0)** | Groq daily token quota exhausts mid-run during offline generation (S2, gap-fill, copy) | A partial run leaves the knowledge layer in an inconsistent state — some occasions populated, others not, with nothing marking which | Per-item status persistence, not per-batch — same lesson as the parent project's `llm_jobs` table. A quota-exhausted run resumes exactly where it stopped | ✅ **RESOLVED** |
| **6.2 (P0)** | Groq returns malformed JSON | Silent parse failure either crashes the pipeline or, worse, records a wrong value as valid | Strict schema validation; one retry with a stricter instruction; then record as `generation_failed` and fall back to a template. Never silently trust a partial parse — the parent project hit exactly this | ✅ **RESOLVED** |
| **6.3 (P1)** | Docker Postgres is not running when a pipeline fires | Every phase depends on it; the parent project has already been bitten by Docker Desktop not auto-starting | Connection check with a clear error at the top of every entry point, not a stack trace 200 lines in | 🔨 **GUARD** |
| **6.4 (P1)** | The taxonomy changes after embeddings, occasion mappings and copy have been generated | Stale embeddings and stale mappings silently point at leaves that no longer mean what they meant. Parallel to parent `edge_case.md` 7.4 | Version the taxonomy (`taxonomy_version`). Every derived row records the version that produced it. A version bump invalidates embeddings, re-triggers the gold-set check, and orphans affected copy | ✅ **RESOLVED** |
| **6.5 (P1)** | Synthetic personas are hand-authored, so the demo is only ever tested against flattering cases | The "does removing the one convenient example break it?" test fails | Include at least one **adversarial persona** as a shipped fixture: empty history, all-sensitive cart, and a persona whose entire history sits in one leaf | ✅ **RESOLVED** |
| **6.6 (P2)** | Local disk growth — OFF dump, cached images, embeddings | Not a blocker at this scale | Periodic cleanup; the OFF raw dump can be deleted after import and re-downloaded if needed | 📋 **DOCUMENTED** |

---

## 7. Amendments summary

Changes to `phased_architectureMVP.md` that this document supersedes:

**Schema**
- `leaf`: `UNIQUE (l1, l2, leaf_name)` replaces `UNIQUE (leaf_name)` · `consideration_cost NOT NULL CHECK (1..5)` · new `ubiquitous BOOLEAN` · new `servable BOOLEAN` · new `typical_price_band_paise int4range`
- `product`: `leaf_id NOT NULL` · new `price_provenance` column
- `occasion`: new `aliases TEXT[]` · new `sensitive BOOLEAN`
- `occasion_source_vote`: new `match_kind` column
- **New table** `suggestion_log` — powers the breadth quota *and* the adjacency metric

**Logic**
- Proposal resolution is threshold-gated (C1) and fuzzy matches are recorded as weaker
- Source independence is computed, not assumed (C2)
- Ubiquitous-leaf suppression added to gap candidates (2.3)
- Ranker returns *nothing* when no candidate is affordable (3.1)
- The user's own list joins cart and history as an exclusion set (3.2)
- Substring resolutions on multi-token input are demoted, never auto-accepted (3.8)
- Sensitivity applies to occasions as well as leaves (2.5)

**Effort**
- **Phase 1: +0.5–1 day** for the OFF category mapping, which is a §6-class problem rather than a script (1.4)
- **Phase 1.0 gains a second gate:** the Hinglish resolution check (C4), which is go/no-go on the AI core

**Claims that must be softened in the report**
- Prices are synthetic throughout — the budget mechanism demonstrates an algorithm, not real affordability (C3)
- Adjacency distribution is a real mechanism measured against a synthetic population (5.4)
- Illumination rate is an upper bound on consideration, not a measure of it (5.3)
- If the Hinglish check fails, the AI story is trigram matching with embedding assist — weaker, and to be reported as such (C4)

---

## 8. Priority summary

**Must be handled before anything can be trusted (P0):** the hallucination filter (C1) · source-independence double-counting (C2) · the missing price source (C3) · Hinglish resolution (C4) · leaf uniqueness (1.1) · orphan products (1.2) · the ranker's divisor (1.3) · OFF category mapping scope (1.4) · recipe corpus licensing (2.1) · ingredient normalisation (2.2) · staple suppression (2.3) · occasion alias resolution (2.4) · sensitive occasions (2.5) · the all-zero ranker (3.1) · list exclusion (3.2) · the missing suggestion_log (3.3) · budget parsing (3.4) · badge separation (4.1) · demo determinism (4.2) · the test-set availability check (5.1) · split accuracy reporting (5.2) · Groq quota resumption (6.1) · malformed JSON (6.2)

**Before results are shown (P1):** everything marked P1 — mostly about not over-claiming and not shipping confidently-wrong output.

**Documented, not solved (P2):** OFF data quality, ODbL attribution, regional occasion drift, cold start, catalogue-size effects on adjacency, disk housekeeping. These belong in the report's limitations section.

---

## 9. The single most important consequence

**C1 and C4 together mean the two things the architecture presents as its strongest claims are the two least verified.**

The taxonomy join was described as making LLM generation structurally safe — it did not, until fixed. The `kothmir` example was presented as proof that embeddings earn their place — and the parent project had already documented that this model fails on exactly that input class.

Both are now handled, but the pattern is worth naming: **the parts of a design that feel most obviously correct are the parts nobody checks.** Phase 1.0's two gates — OFF coverage and Hinglish resolution — exist because both of those "obvious" claims turned out to need measuring before anything is built on top of them.
