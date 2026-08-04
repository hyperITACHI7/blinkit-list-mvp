# Problem Statement & MVP Definition

**Product:** Blinkit (Indian quick-commerce — 10-minute delivery)
**Metric owner:** Arpit Shukla · Discovery Engine graduation project
**Date:** 2026-07-27
**Companion documents:** [phased_architecture.md](phased_architecture.md) · [edge_case.md](edge_case.md) · [phase5/output/insight_report.md](phase5/output/insight_report.md) · [survey_integration_plan.md](survey_integration_plan.md)

---

## 1. The problem statement

> **Increase the percentage of Monthly Active Customers who purchase products from at least one new category every month.**

This wording is fixed and is the metric the MVP is accountable to. Everything below either serves it or is explicitly marked as not serving it.

### 1.1 Metric definition

| Element | Definition |
|---|---|
| **Numerator** | MACs who, in a given calendar month, complete a purchase in a category they have never purchased before on this platform |
| **Denominator** | All Monthly Active Customers in that month |
| **"New"** | Never purchased before by *that user* — lifetime, not trailing-window |
| **"Category"** | **Level 3 (leaf)** — see §1.2. This is a deliberate change from the Level-1 definition the research was conducted under |

### 1.2 The category-level decision, and why it matters

The research instrument (survey Q5) and the mined-data taxonomy both operate at **Level 1** — 8 and 13 broad buckets respectively. The MVP operates at **Level 3**, the leaf level (`Snacks → Namkeen → Aloo Bhujia`).

This is the single most consequential definitional choice in the project, because it changes the metric from a **depleting stock** to a **renewable** one:

| | Level 1 | Level 3 |
|---|---|---|
| Categories available | 8–13 | ~1,000 |
| Already touched by a weekly buyer | 4–6 | ~25–40 |
| Structurally locked (no need exists) | ~2 | varies |
| **Remaining qualifying events per user** | **~6–8, lifetime** | **~200–360** |
| Metric behaviour | Ceiling decays with tenure — mechanically a *new-user* metric | Renewable; ceiling effectively unbounded |

At Level 1 a tenured customer eventually **cannot** satisfy this metric no matter what the product does. At Level 3 they can satisfy it monthly for years, and — critically — can do so **inside categories they already trust and already shop**, with no new belief about the brand required.

**Honest caveat:** the project holds no Level-3 evidence. `phase0/config/categories.yaml` is Level 1, survey Q5 is Level 1, and `raw_mentions.category_guess` is Level-1-ish. The bridge is §3.4 (Q3 free text) and it is demonstrative, not quantitative. This is stated again in §9.

---

## 2. Context

Blinkit is a 10-minute delivery platform whose core value proposition is speed on small, frequent, low-consideration purchases. Its assortment has expanded well beyond groceries into personal care, beauty, medicines, baby care, pet care, electronics accessories and home goods — but customer behaviour has not expanded with it.

The commercial reason this metric matters: category breadth is the primary lever on basket value and retention in quick commerce, and it is far cheaper than acquiring a new customer. A customer who buys from three categories is materially more valuable and more retained than one who buys from one.

The project is an **independent, zero-budget case study**. There is no access to Blinkit internal data, no production deployment path, and no live user experimentation. All evidence is from public review mining plus a self-run survey.

---

## 3. Evidence base

### 3.1 What was collected

| Source | Volume | Notes |
|---|---|---|
| Mined public reviews | **9,957 raw mentions** across 5 sources | Play Store dominant; Reddit removed from scope 2026-07-20; App Store degraded |
| Classified snippets | **3,211** | 2,990 via LLM adjudication, 221 resolved locally |
| Survey | **21 respondents** (20 Blinkit users) | Self-distributed via researcher's network |
| Interviews | **0** | Not conducted — a material gap, see §9 |

Nineteen pre-defined hypotheses were tested. Six reached **Validated** (≥2 independent mined sources + primary-research corroboration), one **Likely**, twelve **Speculative**.

### 3.2 The headline finding — the penetration cliff

Survey Q5 asked where respondents actually buy each of 8 categories. This is the closest self-reported proxy for the metric itself:

| Category | On Blinkit | Where the demand actually goes |
|---|---|---|
| Snacks & beverages | **19 / 21 (90%)** | — |
| Personal care | 7 / 21 (33%) | Amazon 7 |
| Kitchen & home essentials | 7 / 21 (33%) | Amazon 10 |
| Pet care | 3 / 21 (14%) | **Don't buy at all: 14** |
| Baby care | 2 / 21 (10%) | **Don't buy at all: 12** |
| Medicines | 1 / 21 (5%) | **Local store: 16** |
| Beauty | 1 / 21 (5%) | Specialist app 7 + Amazon 7 |
| Electronics accessories | **0 / 21 (0%)** | **Amazon/Flipkart: 18** |

**One category at 90%, everything else at or below 33%, three categories at or below 5%.**

### 3.3 Three structurally different failure types

The cliff is not one problem. Q5's channel data separates it into three, each requiring a different response:

| Type | Categories | Evidence | Implication |
|---|---|---|---|
| **Contested** | Electronics (18→Amazon), Beauty (14→competitors), Kitchen (10→Amazon) | Demand exists and is actively served elsewhere | A competition problem. Requires displacing an incumbent habit |
| **Offline-locked** | Medicines (16→local store) | Demand exists and goes to *no app at all* | The competitor is the chemist downstairs, not Amazon. Different problem entirely |
| **Absent** | Pet care (14 don't buy), Baby care (12 don't buy) | No need exists | **Not addressable.** Should be excluded from the denominator, not chased |

### 3.4 Basket breadth — the metric at the individual level

Per-respondent count of the 8 categories bought on Blinkit:

| Categories on Blinkit | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 |
|---|---|---|---|---|---|---|---|---|---|
| Respondents | 1 | 8 | 8 | 2 | 1 | 0 | 1 | 0 | 0 |

- **17 of 21 (81%) buy from 2 or fewer categories.** Median 2, mean 1.90
- Since snacks is 19/21, "1 category" almost always *means* snacks. For most respondents the entire Blinkit relationship is one aisle wide

**The denominator correction.** Mean "don't buy" categories per respondent is **1.81**, so mean *addressable* surface is **6.19**, not 8:

- **23.8%** penetration of all 8 categories
- **30.8%** penetration of the 6.19 actually addressable

Roughly a fifth to a quarter of the category surface is structurally dead per user. Chasing it uniformly wastes effort and depresses the metric with unwinnable ground.

### 3.5 The vocabulary finding (Q3, joined to breadth)

Q3 asked what respondents typically order. Joined against their breadth score:

```
breadth=2 | "Mostly snacks (popcorn, diet coke, diet chidwa,
             dairy milk, kitkat, pepsi, sprite, maggi)"
breadth=2 | "Groceries, urgent items like batteries, women care etc"
breadth=1 | "Milk, coffee, chips, chocolate"
breadth=6 | "Groceries / Urgent gifts"
```

Three findings, all from data already held:

1. **The breadth measure understates people.** The first respondent scores **2 categories** while naming **8 distinct products** spanning popcorn, cola, namkeen, chocolate and instant noodles. At Level 1 they are narrow; at leaf level they are broad. *The measurement's own limitation is the argument for the Level-3 reframe.*
2. **Users buy outside the instrument's vocabulary, invisibly.** "Batteries" and "women care" are not among the 8 categories at all. That respondent is already crossing categories and Q5 cannot see it.
3. **Only 3 of 21 used a survey category label.** Everyone else said "grocery/groceries" (the whole trip) or named specific products. **The Level-1 layer is an analyst construct sitting between the two levels users actually think in.** The broadest respondent describes their basket as *"urgent gifts"* — an occasion, not a category.

### 3.6 Segmentation

Breadth cross-tabbed against every demographic collected:

| Slice | Avg breadth | Read |
|---|---|---|
| Location — T3 (4) / Metro (12) / T2 (5) | 2.25 / 1.92 / 1.60 | **No signal** |
| Age — 25-34 (12) / 18-24 (8) / 35-44 (1) | 2.17 / 1.63 / 1.00 | Weak; top band n=1, unusable |
| Frequency — multiple-weekly (6) → rarely (4) | 2.50 → 1.00 | Real but partly circular |
| **Bad experience — none (12) → stopped using (2)** | **2.25 → 1.67 → 1.50 → 1.00** | **Monotonic across all four levels** |

**Demographics do not predict breadth. Behaviour does.** This is why personas in this project are built from the Q5 channel portfolio, not from age or city.

The bad-experience gradient never wobbles across four levels, but cell sizes are 12/3/4/2 — **directional, not significant, and cannot be strengthened** since data collection is closed.

### 3.7 Hypothesis ranking

**Validated** (mined mentions · survey respondents):

| ID | Hypothesis | Mined | Survey | Sentiment |
|---|---|---|---|---|
| H08 | Broken trust | **1,077** | 6 (Q7) | **−0.31** |
| H09 | Price/value skepticism | 503 | 10 (Q6) | −0.05 |
| H02 | Category served elsewhere | 131 | 21 (Q5) | +0.09 |
| H07 | Lack of trust — unproven | 51 | 4 (Q6) | 0.00 |
| H03 | Low awareness | 21 | **18** (17 via Q10) | +0.26 |
| H15 | Low purchase frequency by nature | 16 | 6 (Q6) | −0.20 |

**Likely:** H13 Habit — external (23 mined, 0 survey)

**Speculative** (logged; per project rule, not used to justify prioritisation): H04 (435), H16 (84), H19 (75), H18 (53), H14 (40), H17 (34), H11 (25), H05 (23), H06 (14), H01 (12), H10 (12), H12 (6)

### 3.8 The survivorship-bias correction — critical to reading the above

A public-review corpus can only sample people who **completed a transaction**. Nobody writes a review saying *"I didn't know they sold sunscreen."*

So H08's 1,077 mentions versus H03's 21 is a **50:1 ratio in observability, not importance.** The survey exists precisely to counterweight this, and it inverts the picture: **17 of 21 respondents (81%) selected "Didn't know Blinkit sells them"** on Q10 — making the project's smallest mined hypothesis its single most load-bearing finding.

**This is the most important methodological point in the document.** Any reading that ranks barriers by mined mention count is reading an artefact of who writes reviews.

---

## 4. Root cause analysis

### 4.1 Why the barrier changes character at Level 3

At Level 1, four gates must open in sequence: awareness → mental-model fit → trust → economics. At Level 3, the first three are **inherited, not re-tested**:

- **Mental-model fit** is inherited from the parent category. "A grocery app selling gold coins" is a schema violation; aloo bhujia is schema-*confirming*
- **Trust** is inherited from sibling leaves. A customer whose biscuits arrived broken still orders biscuits
- **Economics** are inherited from the host basket. A ₹80 leaf added to an existing ₹600 cart has no delivery fee of its own and clears any minimum-order threshold

What remains is **retrieval**: does the leaf enter the consideration set at the moment it is relevant?

> **The binding constraint moves from belief to attention.** Stop designing interventions that change what customers *believe*; design interventions that change what they *see, when it matters*.

### 4.2 Why retrieval fails structurally

- **Feed capacity.** A home feed has roughly 20 slots against ~1,000 leaves, and it is optimised for reorder. A reorder-optimised feed *structurally cannot* surface an unbought leaf. (Related: H19, Speculative)
- **Search requires prior knowledge.** Search only works if you know the item's name. You cannot search for what you don't know exists. H03 × H05 compound
- **Navigation depth.** A leaf sits three to four taps behind a Level-2 node the user has never opened
- **The failure is silent.** Non-discovery generates no complaint, no review, no support ticket. It is invisible to every measurement the company currently has — which is exactly why the mined corpus found H03 at 21 mentions

### 4.3 Why H08 and H09 are not the levers for *this* metric

H08 (1,077 mentions) and H09 (503) are the two most-evidenced findings in the project. They are **not** deprioritised because they are unimportant — they are deprioritised because they govern a different quantity:

- **H08 governs the denominator.** Broken trust drives customers out of the MAC pool entirely. It is a churn mechanism, and it is a *fulfilment* problem — expired stock, failed refunds, false "delivered" status — not a software-discovery problem
- **H09 is order-level, not item-level.** Handling, rain and surge charges apply to the basket, not to the marginal leaf inside it

Both are addressed indirectly (§6.7, §6.8) rather than targeted. **Fixing fulfilment quality is out of scope for this MVP** and stated as such in §7.2.

---

## 5. Target customer

### 5.1 ICP

> **An existing Blinkit Monthly Active Customer who orders at least weekly, whose purchasing is concentrated in one to two categories (81% of surveyed respondents), who already trusts the platform enough to transact routinely, and who has unbought leaf categories sitting inside the parent categories they already shop.**

This is deliberately **not** a demographic. §3.6 shows demographics do not predict breadth.

### 5.2 Personas — built from channel portfolio, not demographics

Sorting all 21 respondents by their 8-category channel assignment yields four behavioural shapes:

| Persona | n | Portfolio shape | Competitive situation |
|---|---|---|---|
| **Blinkit-default** | 2 | 6 and 4 categories on Blinkit, almost no dead space | Already broad — retention play, not expansion |
| **Split-portfolio** | ~5 | Buy everything, spread across 4 channels, **zero "don't buy"** | Maximum addressable surface. Highest-value target |
| **Amazon-owned** | ~6 | Amazon holds 3–4 categories | Displacement problem |
| **Local-loyal** | ~4 | **Zero Amazon**, routing to local stores | Not lost to an app — lost to a shop. Least-studied group |

**Primary target: Split-portfolio.** They demonstrate no structural resistance (nothing is "don't buy"), they already multi-home, and their addressable surface is the largest.

---

## 6. The MVP — and what each piece is answering

Every feature below names the evidence that produced it. Features not traceable to evidence are not in the build.

### 6.0 The unifying thesis

> **Customers already cross categories constantly — inside grocery baskets, at item level. The product only ever asks them to cross at the Level-1 boundary, where a competitor already owns the answer or no need exists at all. The barrier is not willingness; it is that the crossing is requested at the wrong altitude.**

Evidence: §3.2 (the cliff), §3.3 (three failure types), §3.5 (item-level vocabulary), §3.4 (81% at ≤2 categories).

---

### 6.1 One input box — natural language in, list out

**What:** A single entry point. Type an item name → adds a line. Type an occasion with a budget ("birthday party, ₹1500") → returns an assembled list. Always list-first; auto-building the cart is optional and never silent.

**Evidence driving it:**
- §3.5 — users describe needs as **products or occasions**, never as category names. Only 3 of 21 used a survey category label; the broadest respondent said *"urgent gifts"*
- **H05 Poor discovery** — 9 of 21 on Q6, plus Q11: *"Hard to find products like UI problem"*
- **H03 Low awareness** — 18 of 21. Keyword search cannot solve this, because search requires already knowing the leaf's name
- §4.2 — retrieval is the bottleneck, and set-level queries ("snacks", "something for guests") are precisely where keyword search fails, returning a 200-tile dump that logs as success

**Connection to the metric:** This **transfers leaf selection from the user to the system.** A user who must name the leaf can only ever buy leaves they can already name. Asked "what do I need for rajma," the system supplies hing — an item the user could not have searched for. The new-category purchase arrives *as the answer to their own question*, not as a recommendation.

---

### 6.2 A home-screen widget that is a running list

**What:** A widget where the user writes down what they need as they think of it. Capture surface, not a display surface.

**Evidence driving it:**
- **H13 Habit — external** (Likely, 23 mentions) — *"for that I automatically open Amazon."* Every in-app surface concedes this before it starts, because it requires the user to have already chosen Blinkit
- **H14 Poor timing** (Speculative, 40) — the need arises when the user is not in the app. *Weak evidence: 2 of the 3 quotes printed under H14 are mis-tagged. Not load-bearing*
- §3.5 — a written list is item-level need in the user's own words, which is exactly the shape Q3 shows people already use
- **Operational constraint:** there is no purchase history available for prediction. A written list is *declared* need — no model, no cold start

**Why a list and not a promo widget:** Display widgets become wallpaper within a week. Capture widgets survive because content accumulates and users don't delete their own content. **The reorder utility pays the rent; discovery rides along.**

**Connection to the metric:** The list captures need **before app selection** — the earliest interceptable point, and the only surface that operates ahead of the H13 reflex. Q3 shows lists naturally contain non-grocery items ("batteries, women care"), so breadth follows automatically from owning the list.

---

### 6.3 Occasion + budget cart assembly

**What:** "Birthday party, ₹1500" returns a complete list, with items the user already buys marked off and gaps highlighted.

**Evidence driving it:**
- §3.5 — *"Groceries / Urgent gifts"* from the highest-breadth respondent. Occasions are how users actually frame non-routine needs
- **H11 High cognitive effort** (Speculative, 25) — *"too many options so I just gave up."* At Level 3 the per-item decision cost is low but catalogue navigation cost is high; this is a choice-set-reduction problem
- **H16 Single-item basket economics** (Speculative, 84 mined, 12 survey) — a leaf riding inside an assembled basket has no standalone delivery economics

**Why budget matters:** It converts an open-ended recommendation into a **constrained optimisation**. Without a budget, "why these items?" has no answer. With one, "these fit ₹1500" is an answer — which is what earns the user's acceptance of the system's choices.

**Connection to the metric:** Occasion assembly naturally spans categories. A party list crosses snacks, beverages, disposables and decorations — several of which will be unbought leaves for most users.

---

### 6.4 Gap detection — marked and unticked, never slipped

**What:** *"You wrote party stuff — 6 things usually needed, you have 4."* Items from unbought categories appear **visibly marked and unticked**, with a one-line reason. Drawn from budget *headroom*, never from the stated budget.

**Evidence driving it:**
- **H03 Low awareness** — 18 of 21. The gap *is* the awareness intervention
- **H19 Algorithmic suppression** (Speculative, 75) — *"my homepage is only ever groceries."* A reorder feed cannot surface unbought leaves
- **H18 Privacy/social discomfort** — 12 of 21 flagged sensitive categories on Q9; Q11: *"Improve your privacy of the packages, especially in the sexual wellness category"* → hence the deny-list in §6.9

**Why "marked and unticked" is non-negotiable — two independent reasons:**

1. **Consent.** An item the user didn't notice adding is a dark pattern.
2. **The metric itself.** A purchase the user didn't intend will not repeat, may be returned, and forms no habit. **Slipping items in games the number without moving the business outcome** — exactly the inflation the 60-day-repeat guard exists to catch.

**Why this framing beats a cart nudge:** A cart nudge *interrupts*. A list gap *completes the user's own stated intent*. Same mechanism, same metric effect, entirely different consent posture — the discovery becomes **invited**.

---

### 6.5 "Remind me" — the free rung

**What:** A reminder against any list line, at a user-chosen time. **Stock-aware: if the item is unavailable, the reminder does not fire** — or fires as a back-in-stock notice instead.

**Evidence driving it:**
- **H14 Poor timing** — need and session don't coincide. *Speculative and weakly evidenced; supporting, not load-bearing*
- **H08 Broken trust** — 1,077 mentions. This rung requires **zero trust**, so the burned segment (breadth 1.00–1.67) is not excluded

**Why stock-awareness is a hard requirement:** A reminder the user asked for, that leads to an out-of-stock item, is worse than no reminder. **The system manufactured the expectation and then broke it** — and a promise the product initiated damages more than one the user initiated. With 1,077 broken-trust mentions this product cannot afford to invent new promise-breaking moments.

**Connection to the metric:** The reminder is **the highest-attention slot in the product** — the user explicitly asked to be interrupted, at a time they chose. It is both consented and timed, making it the single best place to surface an unbought leaf.

---

### 6.6 "Schedule delivery" — the paid rung

**What:** Prepay and choose a future delivery slot. Guaranteed against stockout. Named for the user's benefit (*when it arrives*), not the business's (*capturing revenue early*).

**Evidence driving it:**
- **Out-of-stock as a real barrier** — *"sometimes I just hate to see some items out of stock 😕😞 which sometimes are really important"* (tagged H12)
- **H06 Assortment doubt** — 9 of 21 selected "Limited selection or hard to find." *Instrument defect: this option maps to `[H06, H05]` jointly and cannot separate "thin selection" from "couldn't find it"*
- **§3.2 as independent corroboration** — Electronics 0/21 is consistent with genuinely thin dark-store assortment, not merely poor discovery
- **Structural reality:** a dark store holds a few thousand SKUs against a supermarket's thirty-odd thousand. For the long tail, "unavailable" is the default state, not an exception

**Mechanics — the interface is just slots:**
- Unavailable slots simply **do not render**. No restock cycles, cutoffs, or explanations are shown. The constraint is enforced structurally, not by disclaimer
- **Backstage:** logical reservation, not physical hold. Today's unit keeps selling; a guaranteed line is added to the next replenishment. Inventory turns are unaffected
- Per-SKU eligibility gated on **restock reliability**
- **Hide the reason, show the remedy:** *"Guaranteed — or refunded instantly, automatically"* stays visible at payment
- Internal confidence threshold set conservatively — fewer slots with an absolute guarantee beats more slots with a 95% one

**The refund landmine, named explicitly:** This feature's failure mode is *"we owe you a refund"* — and the dominant sub-theme within H08's 1,077 mentions is refunds failing: *"refund was given as a promo code instead of my money back"*, *"denied my refund citing some company policy."* The remedy line is not decoration; it is the reason the burned segment can climb the ladder at all.

**Connection to the metric:** This is **the only mechanism in the MVP that expands the addressable surface rather than improving navigation of it.** Every other feature can only sell what the dark store already carries. Committed, prepaid demand justifies stocking a SKU that no forecast would justify — and once present, walk-up buyers can purchase it too. It converts unstockable long-tail leaves into buyable ones, in exactly the 0–5% penetration categories.

---

### 6.7 The trust ladder as a design pattern

**What:** Every trust-requiring capability ships alongside a free, no-trust twin. Remind me (free) / Schedule delivery (paid). The user self-selects.

**Evidence driving it:** §3.6 — the bad-experience gradient. Never-burned respondents average **2.25** categories; those who "mostly stopped using the app" average **1.00**. Twelve of 21 report no bad experience.

**Why this matters strategically:** It **sidesteps the unresolved question** of whether broken trust blocks the numerator or the denominator. The project does not have to answer it. Both rungs ship; users sort themselves.

**Bonus — it produces a measured trust signal.** Remind-me → schedule-delivery conversion rate, per user and per category, is a **behavioural** trust index. It is better than any self-reported survey measure, and it detects trust recovery without asking.

**Honest limitation:** the paid rung serves the segment that is *already* broadest (2.25) and structurally excludes the segment with the most headroom (1.00). **It is a retention feature for the healthy segment, not a growth lever for this metric,** and must not be claimed as one.

---

### 6.8 Post-purchase: replenishment estimate

**What:** After purchase, the system estimates when the item will run out. That estimate feeds the widget.

**Evidence driving it:** The gap identified in solution review — knowing *quantity remaining* is worth more than knowing intent. *"I don't need a second haldi."*

**Connection to the metric:** This is what closes the loop — **After feeds Before.** It is also what keeps the widget accurate enough to survive month two, which is the widget's core risk.

---

### 6.9 The engine — how AI is actually used

| Layer | Mechanism | Why |
|---|---|---|
| **Leaf resolution** | Embedding similarity (sentence-transformers) over the leaf taxonomy | The actual AI core. Resolves "kothmir" / "dhaniya" / "coriander" to one leaf — keyword search fails on two of three unless synonyms are hand-maintained forever |
| **Gap detection** | Set difference: `required_leaves EXCEPT (cart ∪ history)` | Correct by construction. No model in the decision path |
| **Sensitive-category deny-list** | Deterministic rule, applied **before** any inference | H18 — 12 of 21. Silent abstention, no announcement, no counter |
| **Phrasing** | LLM, cached, validated to contain the leaf name verbatim and no digits | Structurally prevents invented prices |
| **Bundle compilation** | LLM, **offline**, inner-joined against the real taxonomy | Hallucinated products fail the join and cannot reach a user |

**Why the LLM is kept out of the decision path — measured, not assumed:** this project measured its own classifier at **61.4% accuracy** at temperature=0 (true baseline 54.5%; an earlier 76% figure was inflated by unpinned temperature). A 61%-accurate model gating a mid-session interruption is the failure mode. The model ranks and phrases; deterministic rules decide.

**Note on scope of that number:** 61.4% was measured on a 19-class hypothesis-classification task over review text. Leaf resolution is an easier, different problem. The figure justifies bounding the model's role; it should not be quoted as the expected accuracy of leaf resolution.

---

## 7. Goals and non-goals

### 7.1 Goals

1. Raise the share of MACs purchasing from ≥1 new leaf category monthly
2. Do so **without** manufacturing purchases the customer did not intend
3. Capture declared demand ahead of the session, before the competing-app reflex fires
4. Expand the addressable assortment in low-penetration categories via committed demand

### 7.2 Non-goals — explicitly out of scope

| Not doing | Why |
|---|---|
| **Fixing fulfilment quality (H08, 1,077 mentions)** | Real, dominant, and an operations problem — expired stock, failed refunds, false delivery status. Not solvable in software discovery. Governs the denominator |
| **Changing pricing or fees (H09, 503 mentions)** | A commercial decision, order-level not item-level |
| **Fashion recommendations** | Quick commerce carries near-zero apparel — no assortment to recommend from |
| **Tech/electronics advice** | Fails on H07 (Validated, 51) plus sponsorship suspicion. Electronics is 0/21 for structural reasons a recommender cannot fix |
| **Party planning as a headline use case** | A monthly metric requires monthly behaviour; parties are quarterly. Retained as one demo instance |
| **Chasing structurally absent categories** | Pet 14/21 and Baby 12/21 "don't buy." No need exists — excluded from the denominator per §3.4 |
| **Silent auto-ordering** | Adds payment authorisation, failure handling and a cancellation window for marginal gain over "remind me, tap once" |
| **Level-1 category crossings** | §3.3 — contested, offline-locked, or absent. Structurally blocked |

---

## 8. Success metrics

### 8.1 North Star

> **% of MACs purchasing from ≥1 new leaf category in a calendar month**
> `= MACs with ≥1 first-time leaf purchase ÷ total MACs × 100`

### 8.2 KPI tree

| Level | Metric | Formula | Type |
|---|---|---|---|
| L1 | New-leaf purchase rate | First-time leaf buyers ÷ MACs | Lagging |
| L1 | **Leaf-resolution accuracy** | Correctly resolved ÷ total free-text entries | **Leading** |
| L1 | List retention (week 4) | Widget-active on day 28 ÷ installs | Lagging |
| L2 | List capture rate | Users writing ≥1 line/week ÷ MACs | Leading |
| L2 | Gap-suggestion accept rate | Marked items ticked ÷ marked items shown | Leading |
| L2 | Catalogue illumination | Leaves ever rendered ÷ leaves eligible | Leading |
| L2 | Remind → schedule conversion | Behavioural trust index | Leading |
| **Guard** | **60-day leaf repeat rate** | Repurchased within 60d ÷ first-time leaf purchases | **Anti-inflation** |
| **Guard** | **Cross-parent crossing share** | New leaves outside an already-bought parent ÷ all new leaves | **Anti-inflation** |
| Guard | Scheduled-delivery fulfilment rate | Delivered as promised ÷ scheduled | Trust protection |

**Causal chain:** list capture *(leading)* → leaf resolution *(leading)* → gap acceptance *(leading)* → new-leaf purchase *(lagging)* → 60-day repeat *(lagging)*.

### 8.3 The anti-inflation position, stated plainly

At leaf level this metric is easy to move and therefore easy to fake. Buying a different brand of aloo bhujia could register as a "new category."

**Real progress vs. inflation:**

| Real | Inflation |
|---|---|
| New leaf **repurchased within 60 days** | One-time adds, no repeat |
| Crossings into **previously untouched parent categories** | All crossings adjacent to existing purchases |
| Purchase **deliberately chosen** (list line, scheduled delivery) | Purchase the user didn't notice |

**Falsifiable prediction:** scheduled-delivery-driven new-category purchases — prepaid, planned days ahead — should show materially higher 60-day repeat than gap-suggestion-driven adds. If they do not, the mechanism is not working as theorised.

**Leaf-resolution accuracy does double duty:** it is the AI proof point *and* the list's survival metric. If a user writes five items and two don't resolve, they return to their notes app permanently.

---

## 9. Assumptions, risks and limitations

### 9.1 Riskiest assumptions

| # | Assumption | Status |
|---|---|---|
| 1 | **Users will type natural language into a shopping input** | **Highest risk.** Zero evidence in 21 responses. Ten years of keyword-search training says people type item names, not sentences. Mitigation: the *list* framing rests on a behaviour that demonstrably already exists — everyone keeps a list somewhere |
| 2 | Leaf-level crossings are routine rather than rare | Demonstrated by ~8 Q3 responses. Demonstrative, not quantitative |
| 3 | A capture widget survives past month one | Pattern-based (Notes, Keep); untested here |
| 4 | Committed demand actually reaches procurement | Requires aggregation across a catchment. Cold-start problem |
| 5 | The bad-experience → breadth gradient is causal | Directional only. Cells of 2 and 4. **Permanently untestable** with closed data collection |

### 9.2 Limitations of the evidence

- **n = 21, zero interviews.** Below the ~30 primary-touchpoint credibility threshold. Data collection is closed
- **Self-selected sample.** Distributed via the researcher's own network. Corroboration strengthens plausibility, not generalisability
- **Q6 is leading by construction.** Its options *are* the hypotheses, verbatim — there is no answer that fails to confirm something. H02 showing "21 respondents" is an artefact of the coding rule, not a finding
- **Q8 is hypothetical.** "What would you do if…" produced 11/21 choosing the obvious answer
- **Two compound survey options cannot be separated:** `[H09, H16]` (price vs. basket economics) and `[H06, H05]` (thin selection vs. poor discoverability)
- **Classifier accuracy 61.4%**, with no cheap remaining fix. Aggregate counts are directionally trustworthy; any single label carries real error
- **Visible mis-tagging in the shipped report.** H03's printed mined quotes are about handling charges and stock management; 2 of 3 H14 quotes are about rider tips and cash-on-delivery
- **No Level-3 evidence.** Every artefact is Level 1. §3.5 is the only bridge and it is thin
- **Mined corpus is Play-Store-dominant.** Reddit removed from scope; App Store degraded
- **No production access.** No live experiment is possible; the MVP is a functional prototype on real taxonomy plus clearly-labelled synthetic history

### 9.3 Open questions

1. **Shared/household lists — in scope or explicitly out?** Indian grocery lists are frequently a household object. A single-user list loses to a shared WhatsApp thread. The survey never asked whether anyone shops for a household — a genuine blind spot
2. Does the widget ship as a working prototype or a wireframe? No production access argues for wireframe plus stated scaling path
3. What is the internal confidence threshold for offering a delivery slot?
4. Does occasion-bundle completeness reach the bar? *"You're competing with my wife's WhatsApp list — it has to actually be complete."* Missing the candles kills credibility permanently. This is a curated-content problem, not a model problem

---

## 10. Scope

### 10.1 v1 — During

The occasion/natural-language input box, list state, leaf resolution, and gap detection.

**Why this and not the widget:** the widget's value depends on the same resolution engine, and a stated goal ("birthday party, ₹1500") is entirely self-contained — it needs no purchase history, no prediction model, and no cold start.

### 10.2 Sequencing

| Phase | Mechanism | Status |
|---|---|---|
| **During** | Input box + list + gap detection | **v1 — build** |
| **Before** | Widget capture + reminders | Designed; wireframe |
| **After** | Replenishment estimate → feeds Before | Designed |

Scheduled delivery is a **checkout option**, not a separate feature — future slots added to the normal flow, where prepayment is how you claim one.

### 10.3 The one thing to do first

Hand-build 30 leaves and 5 recipes, then run `required_leaves EXCEPT (cart ∪ history)` manually.

- If the gaps returned are obvious (salt, oil), the product is a *"no bread in cart"* machine and the design needs rethinking **before** 300 taxonomy rows are transcribed
- If they are genuinely non-obvious (hing, kasuri methi), the thesis holds — and those 30 leaves are the first 10% of the taxonomy needed anyway

---

## 11. Traceability summary

| Feature | Primary evidence | Tier |
|---|---|---|
| Level-3 reframe | Q5 cliff (Electronics 0/21) · 81% at ≤2 · Q3 vocabulary | Direct measurement |
| One input box | H03 18/21 · H05 9/21 · Q3 item-level language | Validated + Speculative |
| Widget as list | H13 · H14 · no purchase history available | Likely + Speculative |
| Occasion + budget | Q3 "urgent gifts" · H11 · H16 | Speculative + direct |
| Gap detection | H03 18/21 · H19 · anti-inflation design | Validated + Speculative |
| Remind me | H14 · H08 (free rung needs no trust) | Speculative + Validated |
| Scheduled delivery | Out-of-stock (H12 quote) · H06 9/21 · Electronics 0/21 | Speculative + direct |
| Refund remedy visible | H08 refund sub-theme · H17 | Validated + Speculative |
| Sensitive deny-list | H18 12/21 (Q9) · Q11 verbatim | Direct measurement |
| Bounded LLM role | 61.4% measured in-project | Direct measurement |
| Trust ladder | Bad-experience gradient 2.25 → 1.00 | Direct, small-n |

Features resting primarily on Speculative-tier hypotheses are marked as such and are supported by direct survey measurement wherever possible. **No feature in this MVP rests on a Speculative hypothesis alone.**
