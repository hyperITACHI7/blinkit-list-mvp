"""Phase 5.0 — THE GATE (edgecaseMVP.md 5.1).

    "Count the available strings BEFORE designing the metric around them.
     If fewer than ~60 real strings exist, supplement with deterministic
     perturbations of catalogue names — and report the two sub-samples
     SEPARATELY, since perturbed strings are synthetic and a weaker claim."

The corpus is COMPLAINTS. People writing about a late delivery rarely name the
product, so product strings are sparse and noisy. That must be measured, not
assumed, before any metric is designed on top of it.

CIRCULARITY — the trap this file exists to avoid
------------------------------------------------
The obvious way to mine product strings is to search the corpus for leaf names.
That is worthless: it selects for strings that already match the taxonomy, so
measuring "do these resolve?" would be measuring nothing. Any accuracy figure
from such a sample is guaranteed high and means zero.

So extraction here uses PURCHASE-CONTEXT GRAMMAR ONLY — "ordered X",
"delivered X", "packet of X" — and never touches `leaf` or `leaf_embedding`.
Strings naming products outside the taxonomy are kept deliberately: they are
the only way to test that the resolver fails honestly rather than guessing.

    python probe_corpus.py
"""

from __future__ import annotations

import re
import sys
from collections import Counter

import p5config
from db import get_conn

# Purchase-context patterns. The capture group is the candidate product string.
#
# The determiner group MUST end in `\s+` inside the optional group. Written as
# `(?:a|an|the)?\s*` it matches the leading "a" of "anything" and captures
# "nything" — likewise "again"->"gain", "above"->"bove". That bug inflated the
# first run of this probe by several hundred junk candidates.
_DET = r"(?:(?:a|an|the|some|my|one|two|few|\d+)\s+)?"
PATTERNS = [
    rf"\border(?:ed|ing)?\s+{_DET}([a-z][a-z\s&'-]{{2,40}})",
    rf"\bbought\s+{_DET}([a-z][a-z\s&'-]{{2,40}})",
    rf"\bdeliver(?:ed|ing)?\s+{_DET}([a-z][a-z\s&'-]{{2,40}})",
    rf"\breceived\s+{_DET}([a-z][a-z\s&'-]{{2,40}})",
    r"\b(?:packet|bottle|pack|packs|box|kg|litre|liter|carton)\s+of\s+([a-z][a-z\s&'-]{2,40})",
    rf"\bexpired\s+{_DET}([a-z][a-z\s&'-]{{2,40}})",
]

# Grammar words that mean the capture is not a product. Not taxonomy terms —
# using leaf names here would reintroduce the circularity.
STOP_HEADS = {
    "it", "that", "this", "them", "the", "my", "your", "our", "their", "a", "an",
    "and", "but", "so", "then", "when", "after", "before", "from", "for", "with",
    "order", "orders", "item", "items", "product", "products", "thing", "things",
    "something", "anything", "everything", "nothing", "stuff", "delivery",
    "money", "amount", "refund", "app", "time", "day", "days", "hour", "hours",
    "minutes", "customer", "care", "support", "service", "person", "boy", "guy",
    "agent", "team", "again", "also", "even", "just", "still", "now", "today",
    "yesterday", "tomorrow", "twice", "once", "back", "same", "other", "another",
    "all", "some", "any", "many", "much", "more", "less", "one", "two", "three",
}


def clean(s: str) -> str:
    s = " ".join(s.strip().lower().split())
    s = re.sub(r"\b(from|on|at|in|by|to|via|through)\s+blinkit\b.*$", "", s)
    s = re.sub(r"\s+(and|but|so|because|which|that|when|after|before|however)\b.*$",
               "", s)
    return s.strip(" ,.-'&")


def plausible(s: str) -> bool:
    """Grammar-only plausibility. Never consults the taxonomy."""
    if not (3 <= len(s) <= 40):
        return False
    words = s.split()
    if not words or len(words) > 4:
        return False
    if words[0] in STOP_HEADS:
        return False
    if all(w in STOP_HEADS for w in words):
        return False
    if any(ch.isdigit() for ch in s):
        return False
    return True


def extract(text: str) -> list[str]:
    out = []
    low = text.lower()
    for pat in PATTERNS:
        for m in re.finditer(pat, low):
            c = clean(m.group(1))
            if plausible(c):
                out.append(c)
    return out


def main() -> int:
    with get_conn() as conn:
        total, = conn.execute("SELECT count(*) FROM public.raw_mentions").fetchone()
        rows = conn.execute(
            "SELECT text FROM public.raw_mentions "
            "WHERE text IS NOT NULL AND length(text) BETWEEN 30 AND 1200"
        ).fetchall()

    counter: Counter[str] = Counter()
    with_hit = 0
    for (t,) in rows:
        got = extract(t)
        if got:
            with_hit += 1
        counter.update(got)

    distinct = len(counter)
    once = sum(1 for v in counter.values() if v == 1)

    print("Phase 5.0 — corpus probe (edgecaseMVP.md 5.1)")
    print(f"  mentions scanned        : {len(rows):,} of {total:,}")
    print(f"  mentions yielding a hit : {with_hit:,} ({with_hit / len(rows):.1%})")
    print(f"  distinct candidates     : {distinct:,}")
    print(f"  seen exactly once       : {once:,}")
    print()
    print("  top candidates (extraction never consulted the leaf table):")
    for s, n in counter.most_common(25):
        print(f"    {n:>4}  {s}")

    print()
    print(f"  PROVISIONAL: {distinct} distinct candidates, floor is "
          f"{p5config.MIN_REAL_STRINGS}.")
    print()
    print("  This count is an UPPER BOUND, not the gate result. Purchase-context")
    print("  grammar also captures adverbials ('on time', 'within'), so the share")
    print("  that are genuinely product strings is not knowable by regex — it is")
    print("  knowable only by reading them. `extract_candidates.py` exports a")
    print("  shortlist; the binding count is the labelled set, and 5.1's")
    print("  REAL_ONLY / SUPPLEMENT decision is made in `measure_resolution.py`")
    print("  from labels, not here.")
    print()
    print("  NOTE: many candidates will name products OUTSIDE the 164-leaf")
    print("        taxonomy. Those are kept on purpose — they are the only way")
    print("        to test that the resolver fails honestly instead of guessing.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
