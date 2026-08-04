---
type: runbook
answers:
  - which python interpreter do I use
  - how do I run the app
  - how do I run the verification suites
  - what port / database / schema
  - where is the groq key
  - how do I apply schema changes
updated: 2026-07-31
---

# 01 · Runbook

Everything here is a literal path or command. Copy, don't reconstruct.

## The interpreter — there is no venv inside MVP/

The MVP reuses the **parent project's** venv. This is the single most common
time-waster: `python` on PATH is not the right interpreter and will fail on
`psycopg`, `sentence_transformers` and `dotenv`.

```
C:\Users\anshs\OneDrive\Documents\BhibeChoding\GraduationProject\Discovery Engine\phase0\.venv\Scripts\python.exe
```

In PowerShell, bind it once:

```powershell
$py = "C:\Users\anshs\OneDrive\Documents\BhibeChoding\GraduationProject\Discovery Engine\phase0\.venv\Scripts\python.exe"
```

`& $py script.py` from the script's own folder — the phase configs put sibling
folders on `sys.path` relative to themselves, so **cwd matters**.

## Layout

| Path | What |
|---|---|
| `MVP/build/` | Phase 0–1: config, db, schema, taxonomy, `resolve.py` |
| `MVP/phase2/` | Occasion knowledge + agreement gate |
| `MVP/phase3/` | Engine, budget parser, copy layer, personas |
| `MVP/phase4/` | Flask app, templates, static — **this is the runnable app** |
| `MVP/phase5/` | Instrumentation and the gold test set |
| `MVP/phase6/` | Chat layer + cart builder |
| `MVP/phase7/` | Live "RAG" fallback, sales-pivot persona |
| `MVP/phase8/` | Clarify-then-draft occasion wizard |
| `MVP/phase9/` | Delivery scheduling, illustrative payment |
| `MVP/phase10/` | Category browsing (`category.py`, `category_alias`) |
| `MVP/phase11/` | Proposed items (`proposal.py`, `list_proposal`) |
| `MVP/vault/` | This vault |
| `Discovery Engine/` | Parent project: venv, `.env`, Groq client, corpus |

## Database

Postgres 18 in Docker, **owned by the parent project** — the MVP adds no
infrastructure.

| | |
|---|---|
| Host / port | `localhost:5433` |
| Database | `discovery_engine` |
| Schema | `mvp` (set via `search_path`) |
| Container | `discovery-engine-pg` |
| Corpus table | `public.raw_mentions` — 10,420 rows, NOT in the `mvp` schema |

Check it is up:

```bash
docker ps --filter name=discovery-engine-pg
```

Connect from Python — always via the helper, never a raw connection string:

```python
from db import get_conn
with get_conn() as conn:
    rows = conn.execute("SELECT ...").fetchall()
```

`get_conn()` sets `search_path` to `mvp, public` and autocommits.

⚠️ It sends `search_path` in the connection **startup packet**
(`options=-c search_path=…`), not only as a `SET`. That is what makes the
deployed app safe behind a transaction-mode pooler — see
[[05-decisions#D19]]. Locally the two are indistinguishable, so do not
"simplify" it away.

**Deployed**, `DATABASE_URL` comes from the environment (Neon), not from the
parent project's `.env`. See `deploy/README.md`.

## Groq

Key lives in the parent `.env` as `GROQ_API_KEY`, resolved by
`build/config.py`. Never hardcode it, never print it.

```python
import config
config.add_parent_to_path()
from phase0.llm.groq_client import GroqClient, QuotaExhausted
client = GroqClient()
content, usage = client.chat(messages, max_tokens=300, temperature=0.0)
```

- Model: `llama-3.1-8b-instant` (highest free TPD).
- **Always pass `temperature=config.GROQ_TEMPERATURE` (0.0).** Unpinned
  temperature silently inflated the parent project's error rate for weeks.
- The client handles HTTP 429 with backoff. Rapid-fire bursts are slow, not
  broken. `QuotaExhausted` means genuinely out, not a blip.

## Run the app

Preferred — the browser-preview tooling, never a bare `python app.py` in a
background shell:

```
preview_start { name: "mvp-phase4" }
```

Config lives at `MVP/.claude/launch.json`. Serves <http://localhost:8700>.

Manually:

```powershell
cd MVP\phase4
& $py app.py
```

`preflight()` applies `schema_phase4.sql` **and** `phase6/schema_phase6.sql` on
boot, so schema edits land on restart — no separate migration step.

## Verify everything

Each suite is standalone and needs no running server (Phase 4 uses Flask's
test client).

```powershell
$py = "C:\Users\anshs\OneDrive\Documents\BhibeChoding\GraduationProject\Discovery Engine\phase0\.venv\Scripts\python.exe"
$base = "C:\Users\anshs\OneDrive\Documents\BhibeChoding\GraduationProject\MVP"
foreach ($d in @(@("build","verify_phase0.py"),@("build","verify_phase1.py"),@("phase2","verify_phase2.py"),@("phase3","verify_phase3.py"),@("phase4","verify_phase4.py"),@("phase5","verify_phase5.py"),@("phase6","verify_phase6.py"),@("phase7","verify_phase7.py"),@("phase8","verify_phase8.py"),@("phase9","verify_phase9.py"),@("phase10","verify_phase10.py"),@("phase11","verify_phase11.py"),@("phase12","verify_phase12.py"))) { Set-Location "$base\$($d[0])"; $r = & $py $d[1] 2>$null | Select-String -Pattern "checks passed"; Write-Output "$($d[0])/$($d[1]) -> $r" }
```

Expected: `8/8, 10/10, 8/8, 28/28, 56/56, 13/13, 14/14, 19/19, 11/11, 8/8,
11/11, 10/10, 13/13`. See [[04-numbers#Suite sizes]].

Phase 12 also has a **generalisation** run, which is not part of the sweep
because it makes ~100 live Groq calls and takes minutes:

```powershell
cd MVP\phase12
& $py run_eval.py          # 55 queries; the UNSEEN row is the result
```

## Rebuild the catalogue after editing taxonomy or category aliases

Order matters — each step reads what the previous one wrote.

```powershell
cd MVP\build
& $py load_taxonomy.py            # build/data/taxonomy_seed.csv -> leaf
& $py gen_synthetic_products.py --offline
& $py embed_leaves.py             # REQUIRED: verify_phase1 fails if a leaf has no row
cd ..\phase10
& $py load_categories.py          # phase10/data/category_aliases.csv -> category_alias
cd ..\phase2
& $py run_phase2.py               # re-derives occasion_leaf and servability
cd ..\phase12
& $py enrich_leaves.py            # inferred search metadata for the need engine
```

⚠️ `enrich_leaves.py` is last because it hashes each leaf's FACTS
(`l1|l2|leaf_name|synonyms`) and skips anything unchanged — run it before a
taxonomy edit and it will skip the very rows the edit was about. It is
idempotent, so re-running after is free; `--force` re-derives everything and
`--offline` needs no Groq at all.

⚠️ `embed_leaves.py` is easy to forget. The embedding tier is DISABLED
([[05-decisions#D3]]) so nothing at runtime reads `leaf_embedding` — but
`verify_phase1.py` still asserts every leaf has a row, so skipping it fails
the suite with `embeddings: N/M leaves embedded` and nothing else.

⚠️ `load_categories.py` refuses to load an alias naming a category the
taxonomy doesn't have, so run it AFTER `load_taxonomy.py`. Never patch
`category_alias` directly — see [[06-gotchas#G13]].

## Regenerate the measurements

```powershell
cd MVP\phase5
& $py apply_schema.py; & $py measure_resolution.py; & $py measure_coverage.py; & $py measure_wired.py; & $py report.py
```

`report.py` prints every metric grouped by claim strength — that grouping is
the deliverable, not the raw numbers. See [[04-numbers]].

## Check this vault is still true

```powershell
cd MVP\vault
& $py vault_check.py
```

Fails loudly if the schema, routes or numbers here have drifted from reality.
Run it before trusting anything in [[02-schema]] or [[04-numbers]].

## Related

[[06-gotchas]] — the shell and environment traps that already cost time.
