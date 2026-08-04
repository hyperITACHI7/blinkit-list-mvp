---
type: index
project: Blinkit new-category MVP (NextLeap graduation project)
updated: 2026-07-30
read_first: true
---

# START HERE

> **If you are an agent picking this project up: read this file, then read
> exactly ONE other file from the table below. Do not grep the codebase to
> answer a question that has a row here.**

This vault exists because the last session burned tokens re-deriving things
that were already known: guessing column names that did not exist
(`l1_name`, `bought_at`, `rating`), re-finding the Groq client signature,
re-checking which Python to use, and re-running probes to recover numbers that
were already in the database.

Everything below is **verified against the live system**, not recalled. Re-verify
with `python vault/vault_check.py`.

---

## Routing table — question → the one file to open

| If you need to know… | Open | Don't |
|---|---|---|
| How to run anything, which Python, which port, DB creds | [[01-runbook]] | search for `.venv` |
| A table's columns, a CHECK constraint's allowed values | [[02-schema]] | guess a column name |
| A function signature, an API route, what a module exports | [[03-interfaces]] | grep for `def ` |
| Any measured number, and how strong the claim is | [[04-numbers]] | re-run a probe |
| **Why** something is built the way it is | [[05-decisions]] | re-litigate it |
| A trap that already cost time once | [[06-gotchas]] | rediscover it |
| What is still outstanding | [[07-open]] | infer from TODO diffs |
| The taxonomy: L1 categories, category aliases, sensitive/ubiquitous leaves | [[08-taxonomy]] | query the DB |

---

## The 60-second picture

**Problem statement (fixed, not up for debate):** *increase the share of
Monthly Active Customers who buy from at least one new category each month* —
for Blinkit, Indian 10-minute quick commerce.

**What is built:** a chat-first grocery assistant. You type what you need, it
resolves free text (including Hinglish) to **Level-3 leaf categories** — or,
since Phase 10, to an **L1/L2 category** when you name a shelf rather than an
item — assembles lists for occasions, suggests exactly one adjacent category
with a reason, and builds a cart of concrete products fitted to a budget.
When it recognises nothing, it asks the model once and re-validates every
candidate through the same taxonomy join, then refuses honestly if nothing
survives. It never answers an unrecognised request with a product pitch.

**Thirteen phases, all green:**

| Phase | Folder | What it is | Checks |
|---|---|---|---|
| 0–1 | `build/` | Postgres schema, taxonomy, the resolution cascade | 10/10 |
| 2 | `phase2/` | Occasion → leaf knowledge, multi-source agreement gate | 8/8 |
| 3 | `phase3/` | The engine: assemble, gaps, ranking, abstention, copy | 28/28 |
| 4 | `phase4/` | The surfaces: phone shell, widget, Flask app | 56/56 |
| 5 | `phase5/` | Instrumentation: the honest accuracy measurement | 13/13 |
| 6 | `phase6/` | Chat layer + cart builder | 14/14 |
| 7 | `phase7/` | Live occasion fallback, sales-pivot persona, merch catalog | 19/19 |
| 8 | `phase8/` | Clarify-then-draft occasion flow (budget + real quantity scaling) | 11/11 |
| 9 | `phase9/` | Real delivery scheduling + illustrative early payment | 8/8 |
| 10 | `phase10/` | Category browsing, reachable RAG, honest refusal | 11/11 |
| 11 | `phase11/` | Generated items are proposed as a tick list, never auto-added | 10/10 |
| 12 | `phase12/` | The need engine: situation → needs → concepts → products | 13/13 |

**Deployed**: `render.yaml` + `deploy/README.md`. Four things had to change
before it could run anywhere but this laptop — env-var config, a vendored
Groq client, dropping the unused embedder, and a `wsgi.py` that actually
runs `preflight()`. See [[05-decisions#D19]].

Run every suite: see [[01-runbook#Verify everything]].

---

## Four things that are easy to get wrong

1. **The model decides nothing.** Groq classifies intent, phrases nudge
   copy, and (Phase 7) proposes candidate item names for a live occasion it
   doesn't recognise — every candidate is re-validated through the same
   taxonomy join before anything is shown. Resolution, ranking, product
   choice and budget arithmetic are all deterministic. See
   [[05-decisions#D1]] and [[05-decisions#D14]].
2. **Almost all data is synthetic, and every synthetic field is badged.**
   Products, prices and ratings each carry their own provenance column.
   Never render one badge that implies two of them are real.
   See [[05-decisions#D6]].
3. **The embedding tier is switched OFF** on measured evidence (22% precision)
   for **both** leaf and occasion resolution. Do not re-enable either without
   re-reading [[05-decisions#D3]] and [[05-decisions#D13]].
4. **Numbers here have claim strengths.** `81.2%` and `18.3%` are not
   interchangeable kinds of fact. See [[04-numbers]].

---

## Standing constraints

- **Zero budget, permanently.** Free tiers only (Groq free, local Postgres).
- **Compliance-first sourcing.** No scraping of the live Blinkit catalogue.
  Open Food Facts (ODbL) is the only real product source.
- **No Blinkit production access, no live users, solo builder.**

---

## Opening this in Obsidian

**Open `MVP/` as the vault root — not `MVP/vault/`.**

Obsidian resolves wiki-style links by filename across the whole vault, so
opening the `vault/` subfolder alone would break `[[TODO]]` and leave the phase
READMEs and planning docs out of the graph. Opening `MVP/` pulls in
`TODO.md`, `problem_statementMVP.md`, `phased_architectureMVP.md`,
`edgecaseMVP.md` and every `phaseN/README.md` alongside these notes.

1. Obsidian → **Open folder as vault**
2. Choose `C:\Users\anshs\OneDrive\Documents\BhibeChoding\GraduationProject\MVP`
3. Open `vault/START-HERE.md`

Non-markdown files (`.py`, `.sql`, `.csv`) appear in the file explorer but are
not indexed as notes, so they will not clutter search or the graph.

## Vault conventions

- One fact lives in exactly one file. Everything else links to it.
- Frontmatter `answers:` lists the questions a file settles — grep that first.
- Numbers live only in [[04-numbers]]. If you find a figure in prose
  elsewhere, it is a bug; fix it to a link.
- `vault_check.py` fails if the vault and the live system disagree.
