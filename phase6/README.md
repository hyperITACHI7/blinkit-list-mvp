# MVP Phase 6 — the chat layer and the cart builder

The app's composer is now a **chat box**. Everything typed into it is a
message: the assistant labels it, acts, and answers. When the list is ready it
turns categories into a real cart — highest-rated product per category, fitted
to a budget.

**Status: complete, 14/14 checks passing.**

```bash
cd MVP/phase6 && python apply_schema.py && python verify_phase6.py
```

---

## What this changes about a stated guarantee

Phase 4's README said, in bold: *"No Groq call ever happens in a request."*
**That is no longer true**, and quietly leaving the sentence in place would
have been the dishonest option. A chatbot cannot be pre-generated the way
nudge copy was — `/api/chat` makes one live classification call per message.

What the claim was actually protecting still holds, and is now stated
precisely in `phase4/app.py`:

- Page loads and every non-chat route are still free and instant (§3).
- **Suggestion copy is still read from the `nudge_copy` cache**, never
  generated at request time.
- **The model still decides nothing.**
- Chat degrades to a keyword classifier when Groq is unavailable.

---

## Where the boundary sits

Design Goal 3 is *deterministic decides, model assists*. The interesting
question for a chatbot is where exactly to cut, because "the model replies" is
the obvious design and it is wrong.

| Job | Who does it |
|---|---|
| Label the message, pull out item phrases | **Model** |
| Map a phrase to a category | Phase 1 resolver |
| Decide what goes on the list | Deterministic |
| Choose which product | Deterministic |
| Read prices, fit the budget | Deterministic |
| **Write the reply** | **Deterministic** |

That last row is the load-bearing one. **Replies are composed from what the
deterministic layer actually did**, so the assistant cannot say *"added milk"*
unless a row was written — the sentence is generated *from* the row.

The one sentence the model is allowed to author is the chit-chat reply, where
no action was taken and so no fact can be got wrong. Even that is rejected if
it contains a digit, which structurally prevents an invented price reaching
the screen rather than asking the model not to write one.

### Two structural guards

**The taxonomy join (C1).** Item phrases go through the resolver. A phrase
that does not resolve is kept verbatim as an unrecognised line — never mapped
to a nearby category to make the answer look tidier. The model is never shown
a `leaf_id` and cannot return one, so an invented category is not expressible.
This is what makes `add snacks` answer honestly:

> I don't recognise "snacks", so I kept it written as-is rather than guessing
> what it maps to.

**An unknown label is a failure, not a new intent.** Anything outside the
seven known intents falls back to the keyword classifier (6.2 — never trust a
partial parse).

---

## Ratings did not exist

"Highest rated" needs a rating, and `product` had no such column. There is no
compliant source for real ones: Open Food Facts is a food-facts database with
no retail ratings, and scraping the live catalogue is ruled out by Design
Goal 2.

**So every rating is invented**, and gets its own provenance column exactly
like prices already do (C3 / 4.1). Values derive deterministically from
`product_id`, so they are identical on every machine — a rating that shifted
per run would make "highest rated" unreproducible.

Every cart row carries an `ILLUSTRATIVE RATING` badge, and `verify_phase6.py`
fails if any row ever claims `rating_provenance = 'REAL'`.

---

## The cart builder

Choice rule, a **total** order so the same list always builds the same cart:

```
rating DESC, price ASC, product_id ASC
```

Without the last key two equal products would swap between runs — the same
defect 4.2's seed exists to prevent.

Fitting the budget runs in two stages, and the order matters:

1. **Downgrade** — swap the costliest line for a cheaper product *in the same
   category*, best-rated among the affordable ones.
2. **Drop** — only once no downgrade can help. Most expensive first, so the
   largest number of items survives.

**A cheaper brand of what you asked for beats a missing item**, so stage 1
runs to exhaustion before stage 2 begins. Measured across five budgets from
90% down to 15% of the unconstrained total: the budget is never exceeded.

Nothing is ever dropped silently. Every omission is recorded and surfaced —
an item that vanishes without a word is the one outcome a shopper cannot
recover from.

---

## A bug the first live run caught

`remove paneer` removed it from the list and the assistant said *"Removed
Paneer."* — while the cart beside it still showed **Paneer at ₹19**.

The cart was being treated as a separate document when it is a **view of the
list**. Any list mutation now rebuilds it on the same budget, including from
the widget and the list's own delete button. `cart_state` exists to remember
that budget, so a rebuild does not silently discard the constraint the shopper
just set.

Asserted directly: remove the only item, cart goes 1 → 0.

---

## Files

| File | Purpose |
|---|---|
| `chat.py` | Intent classification, the actions, and the replies |
| `cart.py` | The builder. **No model appears anywhere in this file** |
| `schema_phase6.sql` | ratings, `chat_turn`, `cart_line`, `cart_omission`, `cart_state` |
| `verify_phase6.py` | 14 checks, mostly on the boundary rather than outputs |

Wired into `phase4/app.py` as `/api/chat`, `/api/chat/history`,
`/api/chat/reset` and `/api/cart`.

---

## What is worth being sceptical about

- **Intent accuracy is unmeasured.** Phase 5 built a hand-labelled test set
  for resolution precisely because an unmeasured accuracy claim is worthless.
  The same has not been done for the classifier — the seven cases in
  `verify_phase6.py` prove the offline path works, they are not a benchmark.
- **Ratings are fiction**, so "highest rated" demonstrates a *mechanism*, not
  a good recommendation.
- **Groq's free tier rate-limits** under rapid-fire messages. The client backs
  off and retries; a burst is slow rather than broken.
