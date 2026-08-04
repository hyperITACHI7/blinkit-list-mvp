# Deploying

## What has to be true

The app needs three things and nothing else: a Postgres with `pgvector` and
`pg_trgm`, a `DATABASE_URL`, and (optionally) a `GROQ_API_KEY`.

Without the Groq key it still runs — intent classification falls back to the
deterministic keyword classifier and the model-written lines are replaced by
templates. That is a designed fallback, not a degraded mode nobody tested
(`vault/05-decisions.md` D10).

## The database: Neon, not Render

⚠️ **The blueprint deliberately does NOT create a database.** Render allows
one free Postgres per account; declaring another fails the whole blueprint
with *"cannot have more than one active free tier database"* and cancels the
web service with it. Render's free Postgres is also **deleted after 90
days**, which is a poor fit for something meant to stay linkable.

So the database lives on **Neon** (free tier: pgvector available, no 90-day
expiry) and Render runs only the web service. Nothing in the app cares —
everything it owns is namespaced into a schema called `mvp`
(`build/config.py:SCHEMA`), so any Postgres with `vector` and `pg_trgm`
available will do.

1. Create a project at [neon.tech](https://neon.tech). Any region; pick one
   near your Render region to keep latency down.
2. Copy its connection string. It looks like:
   `postgresql://user:pass@ep-xxx-pooler.region.aws.neon.tech/neondb?sslmode=require`
3. Seed it **once**, from your machine:

```bash
psql "<neon connection string>" -f deploy/seed.sql
```

4. Paste the same string into Render's `DATABASE_URL` prompt.

### Pooled or direct — either works, and here's why that matters

Neon offers two hosts: `ep-xxx-pooler...` (PgBouncer, transaction mode) and
`ep-xxx...` (direct). **Prefer the pooler** — this app opens a fresh
connection per request and does not pool, so the pooler is doing real work.

That is only safe because `db.get_conn()` sends `search_path` in the
connection **startup packet** (`options=-c search_path=mvp,public`), not just
as a `SET` afterwards. Under transaction pooling with autocommit, every
statement can land on a different backend, so a plain `SET search_path`
silently stops applying and every unqualified table name fails to resolve.
If you ever remove that `options=` argument, switch to the direct host.

## Render

`render.yaml` in the repo root is a blueprint: **New → Blueprint**, point it
at the repo. It creates the web service and prompts once each for
`DATABASE_URL` (the Neon string) and `GROQ_API_KEY`.

`preflight()` creates the tables on boot, but not the *data* — see below.

To **re-seed**, drop the schema first. The table creates in the dump are not
idempotent and will collide with an already-seeded schema:

```bash
psql "$DATABASE_URL" -c 'DROP SCHEMA mvp CASCADE;'
psql "$DATABASE_URL" -f deploy/seed.sql
```

## Why the data is a dump and not a build step

The build scripts cannot run on the host:

- `phase2/run_phase2.py` mines the parent project's corpus
  (`public.raw_mentions`, 10,420 rows) which is not in this repo and is not
  ours to redistribute.
- `phase3`'s nudge-copy cache is 138 rows of live Groq output.
- `build/gen_synthetic_products.py` is deterministic but seeded off data the
  first two produce.
- `phase12/enrich_leaves.py` is ~45 live Groq calls against a free tier that
  rate-limits hard; a full run takes minutes of backoff and would blow the
  build timeout. Its output is in the dump.

So `seed.sql` is `pg_dump --no-owner --no-privileges -n mvp` — the `mvp`
schema only, ~4.1 MB, 34 tables (Phase 12 added `leaf_enrichment` and
`need_plan_log`). It contains no credentials and no personal
data: every product, price and rating is synthetic and badged, except 13
real Open Food Facts rows which carry their own provenance.

Verified by restoring into an empty database: loads with **zero errors** and
yields 264 leaves, 796 products, 42 occasions, 138 nudge-copy rows, 82
category aliases and 264 `leaf_enrichment` rows — the same counts
`vault_check.py` asserts.

⚠️ **`leaf_enrichment` must be in the dump.** It is what the Phase 12 need
engine searches against, and it cannot be rebuilt on the host. Without it the
app still runs — the authored resolver tiers carry every query — but
situational requests ("my phone keeps dying in the car") stop finding
anything, silently, with no error anywhere. If a deployed copy answers
product names fine and situations badly, check that table first.

Regenerate it after a taxonomy change:

```bash
pg_dump --no-owner --no-privileges --no-tablespaces -n mvp "$DATABASE_URL" \
  > deploy/seed.sql
```

Then **three edits by hand**, all of which the committed file already has:

1. Add `CREATE EXTENSION IF NOT EXISTS vector;` and `... pg_trgm;` at the top
   — `pg_dump -n mvp` does not carry extensions, and both are required
   (`leaf_embedding` is `VECTOR(384)`, phase 10's alias index is
   `gin_trgm_ops`).
2. **Delete the `SET transaction_timeout = 0;` line.** `pg_dump` 17+ emits
   it, the GUC does not exist before Postgres 17, and `psql` aborts the
   whole file on an unrecognised parameter. This is the one thing most
   likely to break a restore onto an older server, and it is silent until
   you try.
3. Keep the explanatory header.

⚠️ The restore was verified against Postgres 18 (the local container).
`render.yaml` asks for **16**, which the file should now load into since the
one known 17+ construct is gone — but that specific combination has not been
exercised. If a restore fails on Render, read the *first* error: it will name
the offending statement, and the fix is almost certainly another
version-gated `SET`.

## Free-tier realities

| | |
|---|---|
| Render web service sleeps | after ~15 min idle; first request then takes ~50 s |
| Neon database sleeps | after ~5 min idle, but wakes in well under a second |
| Neon free storage | 0.5 GB; the seed is ~3.5 MB, so this is not a concern |
| Groq free tier | rate-limited; a public URL means anyone can spend it |
| Memory | 512 MB, which is why `sentence-transformers`/`torch` are not installed (D19) |

The 90-day deletion that applies to Render's free Postgres does **not**
apply to Neon — that is the main reason the database lives there.

The two sleep behaviours compound on the first visit after a quiet period:
Render wakes (~50 s), then Neon wakes (sub-second). Subsequent requests are
normal. Nothing is lost either way.

## What is NOT real in a deployed copy

Everything the local build already badges, plus one thing worth repeating:
**the delivery slots are still a wireframe.** Choosing one is real — it is
persisted and re-validated server-side — but there is no logistics behind
the times, and an "available" hour is a claim about the prototype, not about
any courier. See `vault/05-decisions.md` D15.
