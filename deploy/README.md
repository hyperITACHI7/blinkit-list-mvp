# Deploying

## What has to be true

The app needs three things and nothing else: a Postgres with `pgvector` and
`pg_trgm`, a `DATABASE_URL`, and (optionally) a `GROQ_API_KEY`.

Without the Groq key it still runs — intent classification falls back to the
deterministic keyword classifier and the model-written lines are replaced by
templates. That is a designed fallback, not a degraded mode nobody tested
(`vault/05-decisions.md` D10).

## Render

`render.yaml` in the repo root is a blueprint: **New → Blueprint**, point it
at the repo. It creates the web service and a free Postgres, wires
`DATABASE_URL` automatically, and prompts once for `GROQ_API_KEY`.

Then seed the database **once**:

```bash
psql "$DATABASE_URL" -f deploy/seed.sql
```

`preflight()` creates the tables on boot, but not the *data* — see below.

## Why the data is a dump and not a build step

The build scripts cannot run on the host:

- `phase2/run_phase2.py` mines the parent project's corpus
  (`public.raw_mentions`, 10,420 rows) which is not in this repo and is not
  ours to redistribute.
- `phase3`'s nudge-copy cache is 138 rows of live Groq output.
- `build/gen_synthetic_products.py` is deterministic but seeded off data the
  first two produce.

So `seed.sql` is `pg_dump --no-owner --no-privileges -n mvp` — the `mvp`
schema only, ~3.5 MB, 32 tables. It contains no credentials and no personal
data: every product, price and rating is synthetic and badged, except 13
real Open Food Facts rows which carry their own provenance.

Verified by restoring into an empty database: loads with **zero errors** and
yields 264 leaves, 796 products, 42 occasions, 138 nudge-copy rows and 82
category aliases — the same counts `vault_check.py` asserts.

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
| Web service sleeps | after ~15 min idle; first request then takes ~50 s |
| Free Postgres | **deleted after 90 days** — re-run the seed on a new one |
| Groq free tier | rate-limited; a public URL means anyone can spend it |
| Memory | 512 MB, which is why `sentence-transformers`/`torch` are not installed (D19) |

## What is NOT real in a deployed copy

Everything the local build already badges, plus one thing worth repeating:
**the delivery slots are still a wireframe.** Choosing one is real — it is
persisted and re-validated server-side — but there is no logistics behind
the times, and an "available" hour is a claim about the prototype, not about
any courier. See `vault/05-decisions.md` D15.
