"""Assert this vault still matches reality.

A stale vault is worse than none: it is confidently wrong, and an agent that
trusts it skips the check that would have caught the error. So every factual
claim in the notes is re-derived from the live system here and compared.

This is the same discipline the rest of the project uses — `verify_phaseN.py`
asserts the code's claims, this asserts the documentation's.

    python vault_check.py

Exit 0 = the vault can be trusted. Non-zero = fix the note, not this script.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

VAULT = Path(__file__).resolve().parent
MVP = VAULT.parent
for p in (MVP / "build", MVP / "phase3", MVP / "phase6"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from db import get_conn          # noqa: E402
import config                    # noqa: E402
import resolve as resolvelib     # noqa: E402


class R:
    def __init__(self):
        self.bad = []
        self.n = 0

    def eq(self, label, want, got, note=""):
        self.n += 1
        ok = want == got
        if not ok:
            self.bad.append((label, want, got))
        mark = "ok  " if ok else "STALE"
        extra = f"  {note}" if note and ok else ""
        print(f"  {mark}  {label}: {got}{extra}"
              if ok else f"  {mark}  {label}: vault says {want!r}, reality is {got!r}")
        return ok

    def true(self, label, cond, detail=""):
        self.n += 1
        if not cond:
            self.bad.append((label, True, False))
        print(f"  {'ok  ' if cond else 'STALE'}  {label}: {detail}")
        return cond


def note(name: str) -> str:
    return (VAULT / name).read_text(encoding="utf-8")


def num_in(text: str, pattern: str):
    """Pull the first capture of `pattern` from a note, as a string."""
    m = re.search(pattern, text)
    return m.group(1) if m else None


def main() -> int:
    print("Vault check — does the documentation still match the system?\n")
    r = R()

    # ---- the files exist -------------------------------------------------
    expected = ["START-HERE.md", "01-runbook.md", "02-schema.md",
                "03-interfaces.md", "04-numbers.md", "05-decisions.md",
                "06-gotchas.md", "07-open.md", "08-taxonomy.md"]
    missing = [f for f in expected if not (VAULT / f).exists()]
    r.true("all notes present", not missing,
           f"{len(expected)} notes" if not missing else f"missing {missing}")

    # ---- every wikilink resolves ----------------------------------------
    stems = {f[:-3] for f in expected} | {"TODO"}
    broken = []
    for f in expected:
        for link in re.findall(r"\[\[([^\]|#]+)", note(f)):
            target = link.split("/")[-1].strip()
            if target and target not in stems:
                broken.append(f"{f} -> {link}")
    r.true("no broken wikilinks", not broken,
           "every [[link]] resolves" if not broken else f"broken: {broken[:5]}")

    numbers = note("04-numbers.md")
    schema = note("02-schema.md")
    taxonomy = note("08-taxonomy.md")
    interfaces = note("03-interfaces.md")

    with get_conn() as conn:
        # ---- counts ------------------------------------------------------
        leaves, = conn.execute("SELECT count(*) FROM leaf").fetchone()
        r.eq("leaf count", "264", str(leaves))

        l1s, = conn.execute("SELECT count(DISTINCT l1) FROM leaf").fetchone()
        r.eq("L1 count", "18", str(l1s))

        prods, real = conn.execute(
            "SELECT count(*), count(*) FILTER (WHERE provenance='REAL_OFF') "
            "FROM product").fetchone()
        r.eq("product count", "796", str(prods))
        r.eq("real products", "13", str(real))

        occ, servable = conn.execute(
            "SELECT count(*), count(*) FILTER (WHERE servable) FROM occasion"
        ).fetchone()
        r.eq("occasion count", "42", str(occ))
        r.eq("servable occasions", "30", str(servable))

        sens, ubiq = conn.execute(
            "SELECT count(*) FILTER (WHERE sensitive), "
            "count(*) FILTER (WHERE ubiquitous) FROM leaf").fetchone()
        r.eq("sensitive leaves", "11", str(sens))
        # 2 = Onion, Salt. NOT the 10 rows the taxonomy CSV marks
        # ubiquitous — that column is only a seed. gate.mark_ubiquitous()
        # wipes it and recomputes from measured occasion frequency on every
        # run_phase2.py, so between load_taxonomy.py and run_phase2.py this
        # count reads 10 and means nothing. Only sample it after a COMPLETE
        # rebuild.
        r.eq("ubiquitous leaves", "2", str(ubiq))

        syn, = conn.execute(
            "SELECT sum(cardinality(synonyms)) FROM leaf").fetchone()
        r.eq("synonym count", "576", str(syn))

        review, = conn.execute(
            "SELECT count(*) FROM occasion_leaf WHERE status='review'").fetchone()
        r.eq("review queue", "338", str(review))

        aliases, = conn.execute(
            "SELECT count(*) FROM category_alias").fetchone()
        r.eq("category aliases", "82", str(aliases))

        enriched, = conn.execute(
            "SELECT count(*) FROM leaf_enrichment").fetchone()
        r.eq("leaf_enrichment rows", "264", str(enriched))

        # ---- headline metrics match the note ------------------------------
        for metric, pattern in [
            ("resolution_accuracy_real",
             r"`resolution_accuracy_real` \| \*\*([\d.]+)%"),
            ("resolution_false_positive_rate_real",
             r"`resolution_false_positive_rate_real` \| \*\*([\d.]+)%"),
            ("occasion_accuracy",
             r"`occasion_accuracy` \| \*\*([\d.]+)%"),
            ("occasion_false_positive_rate",
             r"`occasion_false_positive_rate` \| \*\*([\d.]+)%"),
            ("illumination_reachable_share",
             r"`illumination_reachable_share` \| ([\d.]+)%"),
            ("adjacency_cross_l1_share",
             r"`adjacency_cross_l1_share` \| ([\d.]+)%"),
        ]:
            row = conn.execute(
                "SELECT value FROM metric_run WHERE metric = %s "
                "ORDER BY measured_at DESC LIMIT 1", (metric,)).fetchone()
            live = f"{row[0] * 100:.1f}" if row and row[0] is not None else "?"
            r.eq(f"metric {metric}", num_in(numbers, pattern), live)

        # ---- schema: every table the vault names still exists -------------
        live_tables = {t[0] for t in conn.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema='mvp' AND table_type='BASE TABLE'").fetchall()}
        named = set(re.findall(r"^### `(\w+)`", schema, re.M))
        named |= set(re.findall(r"^### `(\w+)` ·", schema, re.M))
        ghosts = sorted(named - live_tables)
        r.true("no phantom tables in 02-schema", not ghosts,
               f"{len(named)} tables named, all exist"
               if not ghosts else f"documented but absent: {ghosts}")

        # ---- schema: every column the vault names exists ------------------
        # Catches exactly the failure mode this vault was built for.
        live_cols = {}
        for t, c in conn.execute(
                "SELECT table_name, column_name FROM information_schema.columns "
                "WHERE table_schema='mvp'").fetchall():
            live_cols.setdefault(t, set()).add(c)
        wrong = []
        for table in ("leaf", "product", "list_line", "metric_run",
                      "resolution_eval", "cart_line", "chat_turn",
                      "persona_history"):
            block = re.search(rf"### `{table}`.*?```\n(.*?)```", schema, re.S)
            if not block:
                continue
            for tok in re.findall(r"\b([a-z_]{3,})\b", block.group(1)):
                if tok in live_cols.get(table, set()):
                    continue
                if tok in {"int", "text", "bool", "real", "numeric", "jsonb",
                           "timestamptz", "vector", "double", "smallint",
                           "nullable", "int4range", "PK", "FK", "UNIQUE",
                           "user_id", "and", "the", "on"}:
                    continue
                wrong.append(f"{table}.{tok}")
        r.true("no phantom columns in 02-schema", not wrong,
               "documented columns all exist"
               if not wrong else f"absent: {sorted(set(wrong))[:8]}")

        # ---- CHECK constraint values quoted in the vault ------------------
        src = conn.execute(
            "SELECT pg_get_constraintdef(con.oid) FROM pg_constraint con "
            "JOIN pg_class rel ON rel.oid = con.conrelid "
            "JOIN pg_namespace n ON n.oid = rel.relnamespace "
            "WHERE n.nspname='mvp' AND con.conname = 'list_source_known'"
        ).fetchone()[0]
        for v in ("typed", "occasion", "suggestion", "starter", "widget", "chat"):
            if f"'{v}'" not in src:
                r.bad.append(("list_line source values", v, "absent"))
        r.true("list_line source values documented correctly",
               all(f"'{v}'" in src for v in
                   ("typed", "occasion", "suggestion", "starter", "widget", "chat")),
               "all six sources present in the live CHECK")

    # ---- code facts the vault asserts ------------------------------------
    r.true("embedding tier is still disabled",
           resolvelib.ENABLE_EMBEDDING_TIER is False,
           "ENABLE_EMBEDDING_TIER = False, as [[05-decisions#D3]] states")

    import engine as enginelib
    r.true("occasion embedding tier is still disabled",
           enginelib.ENABLE_OCCASION_EMBEDDING_TIER is False,
           "ENABLE_OCCASION_EMBEDDING_TIER = False, as [[05-decisions#D13]] states")

    for term in ("food", "snacks", "vegetables", "fruits", "groceries", "sabzi"):
        if term not in resolvelib.GENERIC_TERMS:
            r.bad.append(("GENERIC_TERMS", term, "absent"))
    r.true("generic guard still covers the documented words",
           all(t in resolvelib.GENERIC_TERMS
               for t in ("food", "snacks", "vegetables", "fruits",
                         "groceries", "sabzi")),
           f"{len(resolvelib.GENERIC_TERMS)} terms guarded")

    r.eq("taxonomy version", "0.1.0", config.TAXONOMY_VERSION)
    r.eq("groq temperature", "0.0", str(config.GROQ_TEMPERATURE))
    r.eq("embedding model", "all-MiniLM-L6-v2", config.EMBEDDING_MODEL)

    # ---- the interpreter the runbook names actually exists ---------------
    runbook = note("01-runbook.md")
    m = re.search(r"^(C:\\Users\\.*?python\.exe)$", runbook, re.M)
    r.true("runbook interpreter path exists",
           bool(m) and Path(m.group(1)).exists(),
           m.group(1) if m else "no path found in the runbook")

    # ---- API routes named in 03-interfaces still exist --------------------
    appsrc = (MVP / "phase4" / "app.py").read_text(encoding="utf-8")
    live_routes = set(re.findall(r'@app\.(?:get|post)\("([^"]+)"\)', appsrc))
    documented = set(re.findall(r"\| `(/api/[^`]+?)(?:\?[^`]*)?` \|", interfaces))
    documented = {d.split("?")[0] for d in documented}
    gone = sorted(d for d in documented if d not in live_routes)
    r.true("no phantom API routes", not gone,
           f"{len(documented)} routes documented, all live"
           if not gone else f"documented but absent: {gone}")

    undocumented = sorted(x for x in live_routes
                          if x.startswith("/api/") and x not in documented)
    r.true("no undocumented API routes", not undocumented,
           "every /api route is in the vault"
           if not undocumented else f"missing from vault: {undocumented}")

    # ---- servable occasions listed in 08-taxonomy ------------------------
    with get_conn() as conn:
        live_serv = {x[0] for x in conn.execute(
            "SELECT canonical_name FROM occasion WHERE servable").fetchall()}
    missing_names = sorted(n for n in live_serv if n not in taxonomy)
    r.true("all servable occasions listed in 08-taxonomy", not missing_names,
           f"{len(live_serv)} listed"
           if not missing_names else f"absent from note: {missing_names}")

    print()
    if r.bad:
        print(f"{len(r.bad)} of {r.n} claims are STALE. Fix the note, not this "
              f"script — the system is the source of truth.")
        return 1
    print(f"{r.n}/{r.n} vault claims verified against the live system.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
