# MVP Phase 5 — instrumentation

Implements **§9** of [phased_architectureMVP.md](../phased_architectureMVP.md),
with [edgecaseMVP.md](../edgecaseMVP.md) §5 applied.

**Status: complete, 13/13 checks passing.**

```bash
cd MVP/phase5 && python apply_schema.py && python measure_resolution.py && python measure_coverage.py && python measure_wired.py && python report.py
```

---

## The headline

| | Measured | After the fix it triggered |
|---|---|---|
| **Leaf resolution on real corpus strings** | 81.2% | **85.9%** (n=128) |
| **False-positive rate** | 12.6% | **4.2%** (4 of 95) |

Phase 1 reported **100%**. That figure was computed on the 15 transliterated
strings the cascade was *built from*, so it measured memorisation. This one is
measured on strings mined from the corpus and hand-labelled afterwards.

**The gap between 100% and 81.2% is the deliverable of this phase.** A metric
that only ever confirms the thing it was built on is not instrumentation.

The middle column is what the instrumentation *found*; the right column is what
it was worth. See [What the measurement changed](#what-the-measurement-changed).

---

## The methodological trap, and how selection avoids it

The obvious way to build a resolution test set is to search the corpus for leaf
names. That is worthless: it selects for strings that already match the
taxonomy, so the accuracy figure is high by construction and means nothing.

`probe_corpus.py` therefore extracts using **purchase-context grammar only** —
`ordered X`, `packet of X`, `expired X` — and never reads `leaf` or
`leaf_embedding`. Labelling happens afterwards, by hand, and **"no correct
answer exists" is a valid label**.

That last point is what makes the number real. **95 of the 128 real strings
have no correct leaf.** A test set built only of resolvable strings cannot
detect a resolver that guesses — and guessing is precisely what this one turned
out to do 12.6% of the time.

`verify_phase5.py` asserts the independence property by reading
`probe_corpus.py` and failing if it contains a query against `leaf`.

---

## Two samples, never merged (5.1)

5.1 required counting available strings *before* designing the metric. The
count came back **93 real product-naming strings**, above the 60 floor, so the
headline runs on real data alone.

But the corpus had a gap the gate did not anticipate: **it contains no Hinglish
product nouns at all.** Every Hinglish string in it is grammar — *kaise kare*,
*cancel hua*, *nhi ho raha hai*. People complaining about a late delivery write
the product name in English.

So the C4 Hinglish claim **cannot be stronger than synthetic from this corpus**,
and the synthetic sample is reported separately and never averaged in.

### The leak guard earned its place

Any synthetic input already registered as a synonym is excluded at run time.
**23 of 46 were** — `doodh`, `chawal`, `namak`, `aloo`, `dahi`, `maggi` and
seventeen more.

Half the synthetic set would have been testing tier 2 against its own contents.
That is exactly the mistake that produced Phase 1's misleading 100%, and it is
now structurally impossible rather than something to remember.

---

## What the failures reveal

Twelve false positives *as first measured*, clustering into two mechanisms.
Both are now fixed or documented — see
[What the measurement changed](#what-the-measurement-changed).

**Category words resolving to an arbitrary member.** The embedding tier maps a
generic word to whichever leaf sits nearest in vector space:

| input | resolved to | tier |
|---|---|---|
| `vegetables` | Spinach | embedding 0.72 |
| `fruits` | Banana | embedding 0.73 |
| `snacks` | Dark chocolate | embedding 0.61 |
| `food` | Cat food | trigram 0.77 |
| `grocery` | Sugar | embedding 0.56 |

**Substring collisions in the trigram tier.** `ice cream` → **Fresh cream**
(0.79); `cocoa powder` → **Dhaniya powder** (0.74); `coffee maker` → **Instant
coffee** (0.77); `biscuits` → **Dog treats** (0.83, via the synonym *dog
biscuits*).

Raising `TRIGRAM_FLOOR` does not fix these — they all score far above 0.42.

Ten misses share one cause: the resolver has **no head-noun extraction**, so a
complaint modifier defeats it. `broken eggs`, `expired rice` and
`wrong laptop charger` all fail, while `eggs`, `rice` and `charger` all succeed.

Per-row results live in `resolution_eval` because **which** strings fail is more
useful than the percentage.

---

## Claim strength is a column, not a caveat

`metric_run.claim_strength` is the load-bearing field, and `report.py` groups by
it rather than printing a flat table:

| Tier | Metrics | Rule |
|---|---|---|
| `measured` | resolution accuracy, FPR, catalogue size | Quote these |
| `measured_synth` | synthetic resolution accuracy | Quote with "synthetic" attached |
| `upper_bound` | illumination 18.3% | Never quote as attained |
| `mechanism_only` | adjacency 89.1%, crossing 84.2%, repeat 0% | Describes the engine, not customers |
| `not_measurable` | actual metric lift | Null by design |

A flat list of six numbers implies six equally-supported findings when only
three are supported at all. The grouping makes that misreading hard.

**Illumination is a ceiling (5.3):** 18.3% of leaves are reachable across *all*
140 persona × occasion pairs. A real user touches a handful of pairs, so their
attained coverage is strictly lower.

**Adjacency is mechanism-only (5.4):** 89.1% of suggestions cross an L1
boundary, which is the mechanism's own version of the North Star. The ranking is
real; the seven personas are invented.

**Catalogue size ships alongside every share (5.5):** 164 leaves. A percentage
of 164 and a percentage of a real quick-commerce catalogue are not comparable.

---

## A schema change §9 assumed but did not have

§9 calls the 60-day repeat rate "wired, value synthetic". It was neither —
`persona_history` carried **no timestamp column**, so the query could not be
expressed, let alone return a number.

`schema_phase5.sql` adds `bought_at` with deterministic synthetic values across
a 90-day span, so the 60-day boundary is genuinely exercised. **A metric whose
query cannot execute is not wired, it is only described.**

The value is still 0%, for an honest reason now stated in the metric detail: no
persona purchase was authored as a *consequence* of accepting a suggestion, so
the join is empty by construction.

---

## Files

| File | Purpose |
|---|---|
| `probe_corpus.py` | The 5.1 gate. Purchase-context extraction, independent of the taxonomy |
| `extract_candidates.py` | Exports `candidates_raw.csv` for hand-labelling |
| `data/resolution_gold.csv` | 128 hand-labelled corpus strings — **the strong claim** |
| `data/resolution_gold_synthetic.csv` | 46 authored strings; 23 excluded as synonyms |
| `measure_resolution.py` | Headline metric, split by class (5.2) and by gold kind |
| `measure_coverage.py` | Adjacency (5.4) and illumination (5.3) |
| `measure_wired.py` | Tier-2 and tier-3 metrics, tagged as such |
| `report.py` | Grouped by claim strength, strongest first |
| `schema_phase5.sql` | `resolution_eval`, `metric_run`, `persona_history.bought_at` |
| `verify_phase5.py` | 13 checks, mostly on **method** rather than values |

---

## Two bugs this phase caught in its own code

**The determiner regex.** `(?:a|an|the)?\s*` matched the leading *a* of
"anything" and captured `nything` — likewise `again`→`gain`, `above`→`bove`.
The first probe run reported 1,312 candidates; several hundred were that bug.

**The accuracy sum.** `sum(1 for _, _, ok, _ in results)` counted every row
instead of the correct ones, so the first report printed **100.0%** while the
per-class breakdown directly below it showed failures. A metric script that
reports 100% is the one place a bug is least likely to be questioned.

---

## What the measurement changed

The 12.6% false-positive rate was escalated rather than filed, because `snacks`,
`vegetables` and `fruits` are among the most likely words anyone would type into
the box. Two fixes were approved and applied to `build/resolve.py`:

**1. The embedding tier is off.** Precision 2/9. Not a threshold problem — its
correct matches scored 0.69 and 0.56 while its wrong ones scored 0.73, 0.72,
0.61, 0.58, 0.56 and 0.58, so the distributions do not separate and raising
`EMBED_FLOOR` deletes the wins first. Kept behind `ENABLE_EMBEDDING_TIER`
rather than deleted, because §7.1 called embeddings "the AI core" and the
evidence that they are not is worth more than the removed lines.

**2. A generic-term guard runs before the whole cascade.** 32 category-level
words resolve to nothing. `verify_phase1.py` asserts none of them is a real leaf
name or synonym — the guard returns before any lookup, so a term that was
secretly a real category would become silently unreachable, and that is the one
way this fix could do harm.

| | Before | After |
|---|---|---|
| overall accuracy | 81.2% | **85.9%** |
| false-positive rate | 12.6% | **4.2%** |
| `generic` class | 33.3% | **100%** |
| `out_of_taxonomy` | 80.0% | **93.3%** |
| `branded` class | 86.7% | **73.3%** |

**The trade was real and is not hidden.** Eight strings moved to correct;
**two moved to wrong**. `mother dairy paneer` and `mini mogra rice` were being
resolved by the embedding tier and are now missed. That is 8 fewer invented
categories at the cost of 2 brand phrases the synonym table does not cover —
worth taking, and the honest way to state it is that a real capability was
given up, not that a bug was simply removed.

Verified across every phase after the change: **phase 1 10/10, phase 2 8/8,
phase 3 26/26, phase 4 19/19, phase 5 13/13.**

### Still open

Four false positives remain, all one mechanism — trigram substring collisions:

`ice cream` → Fresh cream (0.79) · `cocoa powder` → Dhaniya powder (0.74) ·
`coffee maker` → Instant coffee (0.77) · `biscuits` → Dog treats (0.83, via the
synonym *dog biscuits*)

Fixing these needs head-noun matching in the trigram tier, which is a larger
change and was deliberately not taken. Recorded in [TODO.md](../TODO.md).
