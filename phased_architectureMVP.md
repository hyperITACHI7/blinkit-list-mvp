# MVP — Phased Architecture

**Companion to:** [problem_statementMVP.md](problem_statementMVP.md)
**Prepared:** 2026-07-27
**Constraint:** solo builder · **zero budget, permanently** · no Blinkit production access · no live users

This document translates the MVP definition into a buildable architecture: what gets built in what order, what each phase depends on, what it produces, and — for the two genuinely hard problems — exactly how.

The two hard problems are:

1. **Where do the products come from** when there is no catalogue API and no money (§5)
2. **How does the system know a birthday party needs candles** without hand-authoring a thousand mappings (§6)

Everything else is plumbing.

---

## 1. Design goals

Carried over from the parent project, plus three new ones.

| # | Goal | Consequence |
|---|---|---|
| 1 | **Zero investment.** Every component runs on a permanently-free tier or existing hardware | No line item requires a card on file. Enforced by the budget ledger in §3 |
| 2 | **Compliance-first sourcing.** Every data source has a defensible access method | Rules out live catalogue scraping — see §5.2 |
| 3 | **Deterministic decides, the model assists.** | The LLM never chooses what a user sees. Measured justification: 61.4% classifier accuracy in-project |
| 4 | **Real and synthetic never blur.** | Every row carries provenance; every screen carries a badge |
| 5 | **Minimum manual labour.** Human effort goes to *verification*, never to bulk authoring | §6's multi-source agreement gate exists for this reason |
| 6 | **Structural safety over instructed safety.** | Hallucinations fail a SQL join; sensitive leaves are excluded by a `WHERE` clause, not a prompt |
| 7 | **The spike gates the build.** | §10 — one afternoon decides whether the thesis survives before 300 rows get transcribed |

---

## 2. System overview

```mermaid
flowchart TD
    subgraph P1["Phase 1 — Catalogue (§5)"]
        A1[Open Food Facts bulk dump]
        A2[Public category pages\ntaxonomy only]
        A3[LLM gap-fill\nnon-food leaves]
        A4[(leaf · product\nPostgres)]
        A1 & A2 & A3 --> A4
    end

    subgraph P2["Phase 2 — Knowledge layer (§6)"]
        B1[Recipe corpora\ndish -> ingredients]
        B2[LLM proposal\nevent/situation]
        B3[Embedding association]
        B4[Corpus co-occurrence]
        B5{{Agreement gate\n2+ sources = auto-accept}}
        B6[(occasion_leaf)]
        B1 & B2 & B3 & B4 --> B5 --> B6
        B5 -. single-source .-> B7[Human review queue]
        B7 --> B6
    end

    subgraph P3["Phase 3 — Engine (§7)"]
        C1[Leaf resolution\nembeddings]
        C2[Deny-list\nSQL, runs first]
        C3[Gap detection\nset difference]
        C4[Ranking + breadth quota]
        C5[Copy layer\nLLM, cached]
    end

    subgraph P4["Phase 4 — Surfaces (§8)"]
        D0[Phone frame\nhome screen -> app]
        D1[Input box]
        D2[List state]
        D3[Gap render\nmarked + unticked]
        D4[Widget surface]
        D5[Blinkit design tokens]
        D0 --> D4 --> D2
        D5 -.styles.-> D0 & D1 & D3 & D4
    end

    subgraph P5["Phase 5 — Instrumentation (§9)"]
        E1[Leaf-resolution accuracy]
        E2[Adjacency distribution]
        E3[Illumination rate]
    end

    A4 --> C1
    B6 --> C3
    C2 --> C3 --> C4 --> C5 --> D3
    C1 --> D1 --> D2 --> C3
    C4 --> E2
    C1 --> E1
```

**The load-bearing dependency:** Phase 2 cannot start until Phase 1 produces a leaf table, because the taxonomy join is what makes LLM proposals safe. Build order is not negotiable on that edge.

---

## 3. Zero-cost budget ledger

Every component, with its cost line. This table is the proof of the constraint.

| Component | Choice | Cost | Ceiling / risk |
|---|---|---|---|
| Database | Local Postgres + pgvector (already running in Docker) | ₹0 | Local disk only |
| Embeddings | `sentence-transformers` all-MiniLM-L6-v2, CPU, local | ₹0 | No API, unlimited calls |
| Product data — food | Open Food Facts bulk export (ODbL) | ₹0 | Bulk download, no rate limit, no auth |
| Product data — taxonomy | Public category pages, one-time | ₹0 | Small footprint; see §5.2 |
| Product data — gap-fill | Groq `llama-3.1-8b-instant` free tier, **offline** | ₹0 | 500K TPD — batched, one-time, cached forever |
| Occasion mapping | Public recipe datasets + Groq offline + local embeddings | ₹0 | Same TPD budget; runs once |
| Product images | OFF image URLs (real) + locally-rendered SVG tiles (synthetic) | ₹0 | No image-generation API |
| App runtime | Flask, local | ₹0 | — |
| Scheduling | Windows Task Scheduler | ₹0 | Already in use |
| Human review | Spreadsheet export | ₹0 | Volume kept small by §6.5 |

**Groq is the only rationed resource.** Every LLM call in this architecture is **offline, batched, and cached** — nothing calls the model on a page load. This mirrors the parent project's existing contract and keeps the entire runtime free and instant.

---

## 4. Phase 0 — Foundations

**Build**

- New Postgres schema `mvp` in the existing container (no new infrastructure)
- Reuse `phase1/ingest/common.py`'s connection helper and `phase0/llm/groq_client.py` (temperature pinned to 0)
- Core DDL:

```sql
CREATE TABLE leaf (
    leaf_id            SERIAL PRIMARY KEY,
    l1                 TEXT NOT NULL,          -- Snacks & munchies
    l2                 TEXT NOT NULL,          -- Namkeen & savoury
    leaf_name          TEXT NOT NULL UNIQUE,   -- Aloo bhujia
    synonyms           TEXT[] DEFAULT '{}',    -- {bhujia, sev, aloo sev}
    consideration_cost SMALLINT DEFAULT 1,     -- 1 low ... 5 high (rank penalty)
    sensitive          BOOLEAN DEFAULT FALSE,  -- deny-list membership
    source             TEXT NOT NULL,          -- off | category_page | llm_gapfill
    source_url         TEXT,
    captured_at        TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE product (
    product_id   SERIAL PRIMARY KEY,
    leaf_id      INT REFERENCES leaf(leaf_id),
    name         TEXT NOT NULL,
    brand        TEXT,
    quantity     TEXT,                          -- "200 g"
    price_paise  INT,                           -- integer paise, never float
    image_ref    TEXT,                          -- URL (real) or svg:<slug> (rendered)
    provenance   TEXT NOT NULL,                 -- REAL_OFF | SYNTHETIC_LLM
    source_url   TEXT,
    CHECK (provenance IN ('REAL_OFF','SYNTHETIC_LLM'))
);

CREATE TABLE leaf_embedding (
    leaf_id  INT PRIMARY KEY REFERENCES leaf(leaf_id),
    vec      vector(384)
);
```

**Exit criteria:** schema applied; embedding model loads and encodes a test string; a Groq call succeeds at `temperature=0`.

**Effort:** ~0.5 day.

---

## 5. Phase 1 — The catalogue (the "mockup products" plan)

### 5.1 The requirement

The demo needs products that are **specific enough to be believable, plentiful enough that "Break it" can't be gamed, and legally clean.** Roughly 150–300 leaves and 1,500–3,000 products.

### 5.2 Evaluating the two proposed options honestly

| Option | Verdict |
|---|---|
| **Scrape Blinkit's live catalogue** | ❌ **Rejected as the primary source.** A live commercial catalogue is the platform's core proprietary asset, and scraping it conflicts directly with Design Goal 2 — the parent project explicitly chose licensed Apify actors and official OAuth over unauthenticated scraping. Apify credit is also finite and has been exhausted once already. Rejecting this is a *methodological consistency* decision, not timidity |
| **AI-generate everything** | ⚠️ **Insufficient alone.** Free and compliant, but produces a catalogue with no real brands, no real pack sizes, no images, and nothing an evaluator can verify. A demo built on 100% invented products cannot support the honesty apparatus the problem statement commits to |

**Neither option alone is right. A third source is better than both.**

### 5.3 The chosen approach — a three-tier catalogue

| Tier | Source | Covers | Provenance |
|---|---|---|---|
| **A** | **Open Food Facts** bulk export | Food, beverages, snacks, dairy, staples — *the categories where the metric action actually is* (snacks 19/21) | `REAL_OFF` |
| **B** | Public category pages, **taxonomy only** | The L1→L2→L3 tree structure. **Leaf names, not product listings** | Structural |
| **C** | Groq, offline, gap-fill | Products for non-food leaves where Tier A has no coverage | `SYNTHETIC_LLM` |

**Why Open Food Facts is the right spine:** it is openly licensed (ODbL), distributed as a **bulk download rather than scraped**, and carries real product names, brands, pack quantities, category labels and image URLs — including Indian brands. It gives real, citable, verifiable products at zero cost with zero compliance exposure.

**Why Tier B is defensible where full scraping is not:** category *names* are navigational structure, publicly rendered, and amount to a few hundred strings pulled once. It is categorically different from harvesting a live product-and-price catalogue. Each row stores its `source_url` so the provenance is auditable.

**Why Tier C is bounded:** synthetic products exist only where Tier A genuinely has no coverage (batteries, kitchenware, personal care hardware). They are badged in the database, badged in the UI, and **never** carry a real brand name.

### 5.4 Pipeline

```
1. off_download.py   → fetch OFF export, filter to India-relevant products
2. off_map.py        → map OFF category strings onto the L1/L2/L3 tree
3. taxonomy_seed.py  → load the hand-captured leaf tree (Tier B), one CSV, source_url per row
4. gapfill.py        → for leaves with < 3 products, ask Groq for plausible generics
                       → INNER JOIN against leaf; anything unmatched is discarded
5. embed_leaves.py   → encode leaf_name + synonyms, write to leaf_embedding
6. images.py         → OFF URL where present; else render an SVG tile locally
```

**Step 4's join is the safety mechanism.** The model is asked for products *within a named leaf*. Output that does not resolve to an existing leaf is dropped without review. Hallucination is filtered structurally, not by trusting the prompt.

### 5.5 Product images at zero cost

- **Tier A:** real image URLs from OFF
- **Tier C:** locally-generated SVG tiles — product name, pack size, a colour derived from the parent category. No image-generation API, no cost, and **deliberately non-photographic** so a synthetic product can never be mistaken for a real one

This is an honesty feature disguised as a design constraint: the catalogue *looks* like it has two tiers because it does.

### 5.6 Verify before committing

**Phase 1.0, half a day, gates the rest:** download the OFF export, filter to India, and count how many products land in the target leaves. Open Food Facts is crowd-sourced, so coverage is uneven and must be measured rather than assumed.

- **Good coverage** → Tier A is the spine, Tier C is a thin patch
- **Thin coverage** → invert: Tier C becomes primary, and the honesty badging carries more weight

Do not write the rest of Phase 1 before this number exists.

**Effort:** 2–3 days including the taxonomy transcription grind (which is the real cost — ~150–300 rows by hand).

---

## 6. Phase 2 — The knowledge layer (occasion → leaf)

**This is the hardest problem in the build and the one the user specifically asked to minimise manual work on.**

### 6.1 The problem, stated precisely

Two distinct questions, often conflated:

| Question | Example | Shape |
|---|---|---|
| **Q-A: What does this occasion require?** | "birthday party" → candles, paper plates, cake, cola, namkeen | occasion → leaf set |
| **Q-B: Which of those should we surface?** | user has 4 of 6; which of the 2 gaps do we show? | ranking over a set difference |

Q-A is a **knowledge** problem and is solved in this phase. Q-B is an **algorithm** and is solved in Phase 3 (§7.4). Keeping them separate is what allows Q-A to be verified offline and Q-B to stay deterministic.

### 6.2 Why hand-authoring is the wrong answer

Roughly 60 occasions × 8–15 leaves each is 500–900 pairs. Hand-authoring that is 3–5 days of tedium, is unverifiable, encodes one person's assumptions, and does not extend to the long tail. The requirement is explicit: **as little manual categorisation as possible.**

### 6.3 Four independent sources, none of them manual

| # | Source | Covers | Cost | Strength |
|---|---|---|---|---|
| **S1** | **Public recipe corpora** (open Indian-recipe datasets) | Dishes — "rajma", "shahi paneer", "biryani" | ₹0 bulk download | **Highest accuracy.** Ingredient lists are ground truth, written by cooks, not inferred |
| **S2** | **Groq, offline** | Events and situations recipes cannot cover — "birthday party", "road trip", "monsoon", "exam night" | ₹0, batched once | Broad coverage, unreliable individually |
| **S3** | **Embedding association** | Any occasion phrase vs. all leaf names in one vector space | ₹0, local | Catches semantic neighbours; noisy on function words |
| **S4** | **Corpus co-occurrence** | Mining the existing 9,957 mentions + OFF category co-membership | ₹0, local | Weak signal, but genuinely independent of S1–S3 |

**S1 is the reason this works.** A large share of real occasions are dishes, and for dishes the mapping is *already written down* in public recipe data. That converts the highest-volume slice of the problem from authoring into a **join**.

### 6.4 The taxonomy join — hallucination filtered structurally

Every proposal from every source is resolved against `leaf` before it is allowed to become a row:

```sql
INSERT INTO occasion_source_vote (occasion_id, leaf_id, source, confidence, raw_text)
SELECT :occ, l.leaf_id, :src, :conf, :raw
FROM leaf l
WHERE l.leaf_name = :proposed
   OR :proposed = ANY(l.synonyms)
   OR l.leaf_id = (SELECT leaf_id FROM leaf_embedding
                   ORDER BY vec <=> :proposed_vec LIMIT 1);   -- fuzzy fallback
```

A model that invents "Premium Party Sparkle Mix" produces **zero rows**. No prompt engineering, no review, no trust required.

### 6.5 The agreement gate — this is where manual effort collapses

Directly reusing the parent project's `phase2/nlp/gate.py` pattern: score locally, auto-resolve the confident ends, and send only the ambiguous middle to a human.

```
for each (occasion, leaf) pair:
    n_sources = count of independent sources proposing it

    n_sources >= 2                          -> AUTO_ACCEPT
    n_sources == 1 and S1 (recipe)          -> AUTO_ACCEPT     # ingredient lists are ground truth
    n_sources == 1 and embedding sim >= HI  -> AUTO_ACCEPT
    n_sources == 1 otherwise                -> REVIEW_QUEUE
    n_sources == 0                          -> reject silently
    leaf.sensitive = TRUE                   -> reject silently, regardless of votes
```

**Expected human workload:** if two or more sources agree on the majority of pairs — which is the design assumption to validate — the review queue is a minority of the total, reviewable in a spreadsheet in a couple of hours rather than days. Log the actual auto-accept proportion from the first run and recalibrate rather than trusting this estimate.

**Threshold tuning is a feedback loop, not a guess** — same discipline as the parent project. Hand-label ~50 pairs as a gold set, run the gate over them, and check precision *inside the auto-accepted band*. Precision below ~90% means raise the bar and accept a larger review queue.

### 6.6 Schema

```sql
CREATE TABLE occasion (
    occasion_id    SERIAL PRIMARY KEY,
    phrase         TEXT NOT NULL UNIQUE,   -- "birthday party"
    canonical_name TEXT NOT NULL,
    kind           TEXT NOT NULL,          -- dish | event | situation
    embedding      vector(384)
);

CREATE TABLE occasion_source_vote (
    occasion_id INT REFERENCES occasion(occasion_id),
    leaf_id     INT REFERENCES leaf(leaf_id),
    source      TEXT NOT NULL,             -- S1_recipe | S2_llm | S3_embed | S4_corpus
    confidence  REAL,
    raw_text    TEXT,
    PRIMARY KEY (occasion_id, leaf_id, source)
);

CREATE TABLE occasion_leaf (
    occasion_id INT REFERENCES occasion(occasion_id),
    leaf_id     INT REFERENCES leaf(leaf_id),
    strength    REAL NOT NULL,             -- 0..1, drives ranking and "core vs optional"
    n_sources   SMALLINT NOT NULL,
    status      TEXT NOT NULL,             -- auto_accept | human_confirmed | rejected
    decided_at  TIMESTAMPTZ DEFAULT now(),
    PRIMARY KEY (occasion_id, leaf_id)
);
```

`strength` is what separates **core** items (candles for a birthday) from **optional** ones (streamers). Core items are what completeness is judged on; optional items are where discovery can be seated.

### 6.7 Completeness — the failure mode that matters most

The problem statement flags this as an open question, and it is the real risk: *"missing the candles kills credibility permanently."*

Two defences, neither of which is manual authoring:

1. **Core-item recall check.** For each occasion, hand-list only the 3–5 items a reasonable person would call *obviously required*. Measure whether the pipeline found them. This is a **verification** task (5 minutes per occasion), not an authoring task, and it targets exactly the failure that destroys trust.
2. **Fail visibly rather than silently.** An occasion whose core-recall is below bar is not served. The input box says *"I don't have a good list for that yet"* rather than returning a partial one. A missing feature is survivable; a confidently wrong list is not.

**Effort:** 2–3 days, of which most is pipeline code and roughly half a day is review.

---

## 7. Phase 3 — The engine

One pure function, no side effects, fully testable:

```
resolve(text)                     -> leaf | None
assemble(occasion, budget, user)  -> (list, gaps)
```

### 7.1 Leaf resolution (the AI core)

Encode the user's string, cosine-match against `leaf_embedding`, return the nearest leaf above a floor. Below the floor → "I don't recognise that" rather than a wrong guess.

This is the one place where a model genuinely earns its place: `kothmir` / `dhaniya` / `coriander` are one leaf, and keyword search fails on two of three unless synonyms are hand-maintained forever.

### 7.2 Deny-list — runs first, always

```sql
SELECT 1 FROM leaf WHERE leaf_id = ANY(:cart_leaf_ids) AND sensitive;
```

If any sensitive leaf is in the cart or list, the engine **returns nothing and logs an abstention**. No announcement, no counter shown to the user — silence needs no press release. It is a `WHERE` clause evaluated before any inference, because a prompt instruction is only as reliable as the model.

### 7.3 Gap detection

```sql
SELECT ol.leaf_id, ol.strength
FROM occasion_leaf ol
WHERE ol.occasion_id = :occ
  AND ol.status <> 'rejected'
  AND ol.leaf_id <> ALL(:cart_leaf_ids)
  AND ol.leaf_id <> ALL(:history_leaf_ids)
  AND ol.leaf_id NOT IN (SELECT leaf_id FROM leaf WHERE sensitive);
```

Correct by construction. No model in the decision path.

### 7.4 Ranking — which new category to surface (Q-B)

Among the gaps, exactly one is surfaced. Score:

```
score = strength                          -- how central to the occasion
      × novelty_bonus                     -- ×1.6 if a previously untouched PARENT
      × affordability                     -- 1 if it fits headroom, else 0
      ÷ consideration_cost                -- high-consideration leaves rank last
```

then apply the **breadth quota**: at most *k* of every *m* suggestions may share a parent the user already buys from.

**Why the novelty bonus exists:** §8.3 of the problem statement names cross-parent crossings as the anti-inflation measure. Weighting them in the ranker turns that guard from something measured after the fact into something **enforced by construction**.

**Why affordability is binary:** the discovery item comes out of budget *headroom*, never out of the stated budget. If there is no headroom, nothing is surfaced.

### 7.5 Copy layer

Groq generates the one-line reason, **offline and cached** per `(leaf_id, reason_code)`. Validated: must contain the leaf name verbatim, must contain no digits (structurally preventing invented prices). Validation failure falls back to a template string. Page loads never call Groq.

**Effort:** 2–3 days.

---

## 8. Phase 4 — Surfaces

### 8.1 Surface scope

| Surface | Scope | Rationale |
|---|---|---|
| **Input box** | Build | v1. Type an item → line. Type occasion + budget → list |
| **List state** | Build | Persistent, editable, the artifact everything else attaches to |
| **Gap render** | Build | One line, marked and **unticked**, reason chip, opt-in |
| **Ghost text / chips** | Build | "try: what do I need for rajma?" — nobody types a sentence into a search box on faith |
| **Widget** | Build as a **rendered surface inside the phone frame** (§8.2) — not a native OS widget | No production access, so a real Android/iOS widget cannot be installed. But it must be *shown in context*, not as a floating card |
| **Remind me** | Build (UI + state) | Free rung. Stock-aware: does not fire on unavailable items |
| **Schedule delivery** | **Wireframe** | A checkout option, not a feature. Slots render or don't; the remedy line stays visible |

**Provenance badging is a rendering rule, not a component:** every product tile shows REAL or SYNTHETIC, and every screen carries the legend. This is enforced in the template so it cannot be forgotten.

### 8.2 The presentation shell — how the widget and the app are shown together

**The problem.** The widget's entire strategic claim is that it operates *before app selection* — it is the only surface that fires ahead of the H13 reflex ("for that I automatically open Amazon"). A widget rendered as a card on a web page does not demonstrate that. It demonstrates a card.

**The home screen is not set dressing. It is the argument.** You cannot show interception-before-app-choice without showing the moment of app choice.

**The shell:** one **mobile device frame** rendered inside a normal desktop browser page, with two states and a continuous transition between them.

| State | Contains | What it proves |
|---|---|---|
| **A — Home screen** | A phone home screen: status bar, wallpaper, a grid of app icons **including other shopping apps**, and the list widget occupying a real widget slot | That the widget sits *among* the competing reflex, not inside our app. This is the only frame in which "before app selection" is visible |
| **B — App open** | The full in-app interface: input box, list, gap render, product tiles | The mechanism itself |

**The transition is the demo.** Write a line into the widget on state A → tap it → the app opens on state B **with that line already present**. One continuous motion shows capture-before-session *and* the engine, and proves the two surfaces share one list rather than being two mockups.

**Decisions this settles:**

- **Mobile frame only. No desktop widget.** Quick commerce is mobile-first and a desktop home-screen widget is not a concept that exists for this product. Building both doubles the work for zero argumentative gain
- **The frame is rendered in a desktop browser.** The evaluator opens a URL on a laptop and sees a phone. This is a web prototype of a mobile experience, and it should not pretend otherwise
- **Competing app icons are generic, never real brand marks.** The home screen needs a *plausible* competing shopping app for the interception to read — but reproducing real competitor logos is a trademark exposure the project has no reason to take. Neutral icons with generic labels ("Marketplace", "Store") carry the same meaning
- **Wallpaper is a flat generated gradient**, not a photograph. Zero cost, no licensing question, and it keeps attention on the widget

**Widget states to render** (all three, because a widget that only shows the happy path is not a widget):

1. **Populated** — three or four list lines, one of them the marked-unticked suggestion
2. **Empty** — the first-run state, with the prompt that teaches capture
3. **Reminder fired** — the highest-attention slot in the product, shown as it would actually appear

### 8.3 Design language — match Blinkit

**Requirement: the app and the widget use Blinkit's design language.** A prototype that looks like a generic dashboard reads as a student exercise; one that looks like it could ship reads as product work, and it lets an evaluator judge the *mechanism* rather than being distracted by unfamiliar chrome.

**How the tokens are obtained — observe and record, do not guess:**

- Extract the palette, type scale, corner radii, spacing rhythm, button shapes, tile proportions and iconography conventions from the live public app and website
- Record every token in a single `design_tokens.css` (or `.json`) file, with a short comment naming where it came from — the same provenance discipline applied to everything else in this project
- Do **not** hardcode values from memory or assumption. The palette in particular must come from observation, since brand colour is the single most recognisable element and getting it approximately right looks worse than not trying

**What "design language" covers, and what it does not:**

| Adopt | Do not adopt |
|---|---|
| Colour palette and its semantic roles | The Blinkit **logo** or wordmark |
| Type scale, weights, and hierarchy | Any claim of affiliation |
| Component shapes — buttons, tiles, chips, cards | Real product photography from the live app |
| Spacing rhythm and grid | Live pricing |
| Iconography style and density | |

**The honesty consequence — this matters more, not less, as fidelity rises.** A prototype that closely resembles the real product can be mistaken for the real product. Screenshots travel. So visual fidelity raises the burden on the provenance apparatus rather than lowering it:

1. **A persistent, non-dismissible marker** on every screen and inside the phone frame: *"Concept prototype — not affiliated with Blinkit."* It ships in the layout template, not as a page-level banner someone can crop out
2. **The REAL / SYNTHETIC badging from §5 stays fully visible** and is not softened for aesthetic reasons. If a badge is ugly against the palette, restyle it — never remove it
3. **Use a distinct prototype wordmark** in the app header rather than reproducing the real logo. The design language carries the recognition; the mark does not need to

This is the one place where the project's honesty rules and its visual goals pull against each other, and the resolution is explicit: **fidelity in the design language, clarity about what the thing is.**

**Effort:** 4–6 days — the surfaces themselves, plus roughly a day for the device frame and home-screen state, and half a day for token extraction.

---

## 9. Phase 5 — Instrumentation

Three numbers, in descending order of defensibility.

| Tier | Metric | Why it survives scrutiny |
|---|---|---|
| **Real, measurable now** | **Leaf-resolution accuracy** — mine ~100 real product strings from the existing 9,957-mention corpus, hand-label the correct leaf, publish precision | Real data, real measurement, **zero synthetic contamination.** This is the answer to "where is the AI?" and simultaneously the list's retention metric |
| **Real, measurable now** | **Adjacency distribution** — every emitted suggestion split into same-L2 / same-L1 / cross-L1 | A property of the *engine*, not of user response. Synthetic history cannot contaminate it |
| **Real, measurable now** | **Catalogue illumination** — leaves ever rendered ÷ leaves eligible | An honest upper bound on consideration coverage. Rendered ≠ considered, and the label should say so |
| **Wired, values synthetic** | 60-day repeat · new-parent crossing rate | Pipeline is real and would populate on day one of a live deployment. Labelled as demonstrating the *apparatus*, not an effect |
| **Requires live A/B** | Actual metric lift | Out of scope. Stated, never implied |

**Effort:** 1–2 days.

---

## 10. Build sequence

### 10.0 The gating spike — do this before anything else

**Half a day. It decides whether the thesis survives.**

Hand-build 30 leaves and 5 dishes. Run `required_leaves EXCEPT (cart ∪ history)` by hand against one invented pantry.

- **Gaps are obvious** (salt, oil, onions) → the product is a *"no bread in cart"* machine. Stop and redesign **before** transcribing 300 taxonomy rows
- **Gaps are non-obvious** (hing, kasuri methi, tamarind) → the thesis holds, and those 30 leaves are the first 10% of Phase 1's work

### 10.1 Sequence and estimates

| # | Phase | Output | Effort | Blocks |
|---|---|---|---|---|
| 0 | **Gating spike** | Go / no-go | 0.5 d | **Everything** |
| 1 | Phase 0 — foundations | Schema, clients | 0.5 d | All |
| 2 | **Phase 1.0 — OFF coverage check** | A number | 0.5 d | Phase 1 shape |
| 3 | Phase 1 — catalogue | 150–300 leaves, 1.5–3k products, embeddings | 2–3 d | Phase 2 |
| 4 | Phase 2 — knowledge layer | `occasion_leaf` populated + gold set | 2–3 d | Phase 3 |
| 5 | Phase 3 — engine | `resolve()`, `assemble()`, deny-list, ranker | 2–3 d | Phase 4 |
| 6 | Phase 4 — surfaces | Input box, list, gap render, phone frame + home screen, design tokens | 4–6 d | Phase 5 |
| 7 | Phase 5 — instrumentation | Three real metrics | 1–2 d | Demo |

**Total: 13–19 working days**, sequential, solo. Plan to ~75% of that — the taxonomy transcription and the review queue are the two items most likely to overrun.

**Do the design-token extraction early, not last.** It is half a day and it changes every component built after it. Extracting tokens *after* the surfaces are built means restyling all of them.

### 10.2 Cut list if time compresses

Cut in this order. Each cut is survivable; the ones below the line are not.

1. S4 corpus co-occurrence (weakest of the four sources)
2. Reminder UI (design it, don't build it)
3. Occasion count — ship 15 well-covered occasions instead of 60 thin ones
4. Synthetic Tier C products — narrow the demo to food leaves only
5. Illumination-rate chart
6. Widget states — ship the populated state only, drop empty and reminder-fired
7. Home-screen fidelity — a simpler icon grid, but **never** drop the home screen itself

**Never cut:** the taxonomy join (§6.4), the deny-list (§7.2), provenance badging, leaf-resolution accuracy (§9), **the home-screen state (§8.2), and the non-affiliation marker (§8.3)**. The first four make it honest work rather than a mockup; the fifth is the only place the widget's argument is visible; the sixth is what keeps high visual fidelity from becoming impersonation.

---

## 11. Risks

| Risk | Impact | Mitigation |
|---|---|---|
| **OFF coverage for India is thin** | Tier A collapses; catalogue becomes mostly synthetic | Phase 1.0 measures it before commitment. Fallback is documented, not improvised |
| **Occasion mapping precision is poor** | Wrong items in lists; credibility gone | Gold set gates it. Occasions below core-recall bar are **not served** rather than served badly |
| **The review queue is larger than assumed** | Days of manual work reappear | Log actual auto-accept rate on run one; raise embedding threshold or narrow occasion count |
| **Leaf resolution fails on Hinglish** | The list feature dies — unresolved lines send users back to Keep | Measured explicitly in §9. Synonyms column exists for hand-patching the worst misses |
| **Taxonomy transcription overruns** | Phase 1 balloons | Ship 150 leaves, not 300. Depth in a few L1s beats thin coverage of all |
| **Groq free-tier terms change** | Copy layer and S2 break | Both are offline and cached. A cached copy table keeps working; S2 degrades to a smaller occasion set |
| **Synthetic products read as fake** | Demo credibility | Non-photographic SVG tiles make the tier boundary visible on purpose |
| **High visual fidelity is mistaken for the real product** | A screenshot travels without context and reads as a shipped Blinkit feature | Non-dismissible non-affiliation marker inside the frame (§8.3), distinct prototype wordmark, REAL/SYNTHETIC badges never softened for aesthetics |
| **Design-token extraction is done last** | Every component built before it needs restyling | Scheduled early in Phase 4 (§10.1). Tokens land in one file before any surface is built |
| **The phone frame eats the schedule** | Chrome consumes time meant for the mechanism | Frame is static CSS, not a device-emulation library. Two states, one transition — nothing more |

---

## 12. Open decisions

Carried forward from the problem statement, plus one new.

1. **Shared/household lists** — in scope or explicitly out? Never asked in the survey; a genuine blind spot
2. ~~**Widget** — wireframe or working prototype?~~ **RESOLVED (§8.2):** built as a rendered surface inside a phone frame, with a live home-screen state and a working widget→app transition. Not a native OS widget — that requires production access — and the document says so plainly
3. **Delivery-slot confidence threshold** — what internal certainty justifies showing a slot?
4. **NEW: occasion count for v1.** Fifteen occasions with verified core-recall, or sixty with unverified coverage? *Recommendation: fifteen.* Completeness on a few beats breadth across many — the failure mode is a missing candle, not a missing occasion

---

## 13. What this architecture deliberately does not do

- **No live catalogue scraping.** Rejected on compliance grounds consistent with the parent project's own stated principle
- **No LLM in any decision path.** It resolves nothing, ranks nothing, and chooses nothing a user sees
- **No runtime model calls.** Every LLM output is generated offline and cached; page loads are free and instant
- **No inference from sensitive leaves.** Ever, under any vote count
- **No unbadged synthetic data.** Provenance is a NOT NULL column and a rendering rule
- **No claimed metric lift.** The apparatus is real; the numbers are labelled for what they are
- **No native OS widget.** It requires production access. The widget is a rendered surface inside a phone frame, and the document says so rather than implying otherwise
- **No desktop widget.** Quick commerce is mobile-first; a desktop home-screen widget is not a concept that exists for this product
- **No real competitor logos** on the mock home screen. Generic icons carry the same meaning without the trademark exposure
- **No reproduction of the Blinkit logo, and no implied affiliation.** The design language is adopted; the mark is not. A non-dismissible prototype marker ships inside the frame
