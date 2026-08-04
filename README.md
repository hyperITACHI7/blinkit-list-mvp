# List·proto — a chat-first grocery assistant

> **Concept prototype. Not affiliated with, endorsed by, or connected to
> Blinkit or Blink Commerce Pvt. Ltd.** Built as a NextLeap graduation
> project. Every product, price and rating in it is **synthetic and badged
> as such** — 13 of 796 products come from Open Food Facts (ODbL) and even
> those carry invented prices, because there is no compliant source for
> real ones. Nothing here reflects real inventory, real pricing, or real
> delivery capability.

**Problem it argues about:** increase the share of monthly active customers
who buy from at least one *new category* each month, for Indian
10-minute quick commerce.

**What it does:** you type what you need in plain English (or Hinglish), it
resolves free text to Level-3 leaf categories, offers occasion lists as a
tick list you choose from, suggests exactly one adjacent category with a
stated reason, and builds a cart of concrete products fitted to a budget.

You can also describe a *situation* rather than a product — "my phone keeps
dying in the car", "hosting fifteen people tonight", "I want to make
pancakes" — and it works out what you'd need before it goes looking for
anything to sell you.

---

## The one rule worth knowing

**Deterministic code decides; the model assists.** Groq classifies intent,
phrases nudge copy, and proposes candidate item names — every candidate is
re-validated through the same taxonomy join before anything is shown.
Resolution, ranking, product choice and budget arithmetic are all
deterministic. Chat replies are composed *from what the code actually did*,
so the assistant cannot claim it added milk unless a row exists.

See [`vault/05-decisions.md`](vault/05-decisions.md) — 20 decisions, each
recording the evidence that produced it.

## Documentation

Start at [`vault/START-HERE.md`](vault/START-HERE.md). It routes to exactly
one file per question and self-verifies:

```bash
python vault/vault_check.py
```

33 claims asserted against the live database and code — it fails loudly if
the notes and the system disagree.

## Running it locally

Needs Postgres with `pgvector` and `pg_trgm`, and a Groq API key
(free tier).

```bash
pip install -r requirements.txt
export DATABASE_URL="postgresql://user:pass@localhost:5432/yourdb"
export GROQ_API_KEY="your-key"
psql "$DATABASE_URL" -f deploy/seed.sql     # taxonomy, products, knowledge
gunicorn wsgi:app --bind 0.0.0.0:8700
```

The app degrades to a deterministic keyword classifier when Groq is
unavailable or rate-limited, so it stays usable without a key.

## Deploying

Web service on Render ([`render.yaml`](render.yaml) is a blueprint),
database on Neon. Render's free Postgres is limited to one per account and
is deleted after 90 days, so the database lives elsewhere — the app doesn't
care, since everything it owns is namespaced into an `mvp` schema.

`DATABASE_URL` and `GROQ_API_KEY` are prompted for once and stored
encrypted; neither is ever committed. See
[`deploy/README.md`](deploy/README.md).

## Verification

Thirteen suites, 212 checks, all green:

```bash
cd phase4 && python verify_phase4.py     # and phase0..phase12
```

Several assert an **absence** — that the list stays empty until you commit a
tick list, that a `leaf_id` never offered can't be written, that dropped
cart items are recorded rather than silently lost. Those are the ones that
would rot first.

## Layout

| Path | What |
|---|---|
| `build/` | Schema, taxonomy, the resolution cascade |
| `phase2/` | Occasion knowledge + multi-source agreement gate |
| `phase3/` | Engine: assemble, gaps, ranking, abstention, copy |
| `phase4/` | Flask app, templates, static — **the runnable app** |
| `phase5/` | Instrumentation: honest accuracy measurement |
| `phase6/` | Chat layer + cart builder |
| `phase7/` | Live fallback, sales-pivot persona, merch catalog |
| `phase8/` | Clarify-then-draft occasion flow |
| `phase9/` | Delivery scheduling, illustrative payment |
| `phase10/` | Category browsing |
| `phase11/` | Proposed items (tick list, nothing auto-added) |
| `phase12/` | The need engine: situation → needs → concepts → products |
| `vault/` | The documentation, verified against the system |
