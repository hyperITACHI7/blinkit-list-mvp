# MVP — Blinkit new-category assistant

**Read [`vault/START-HERE.md`](vault/START-HERE.md) before doing anything else.**
It has a routing table that sends you to exactly one file per question. It
exists so you don't re-derive facts that are already written down.

Quick answers to the three things most often needed:

- **Interpreter:** `..\Discovery Engine\phase0\.venv\Scripts\python.exe`
  (there is no venv inside `MVP/`).
- **Run the app:** `preview_start { name: "mvp-phase4" }` → localhost:8700.
- **Is the vault still true?** `python vault/vault_check.py` — 33 claims
  asserted against the live database and code.

Do not guess a column name, a function signature, or a measured number.
`vault/02-schema.md`, `vault/03-interfaces.md` and `vault/04-numbers.md`
have them, verified.
