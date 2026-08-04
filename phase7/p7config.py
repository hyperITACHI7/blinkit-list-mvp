"""Phase 7 configuration. Reuses Phase 0/1/2/3/6 wiring rather than duplicating it."""

from __future__ import annotations

import sys
from pathlib import Path

PHASE7_DIR = Path(__file__).resolve().parent
MVP_DIR = PHASE7_DIR.parent

for p in (MVP_DIR / "build", MVP_DIR / "phase2", MVP_DIR / "phase3", MVP_DIR / "phase6"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

# --- live occasion fallback (Part A) ----------------------------------------
# One extra live Groq call, only on the branch that already failed every
# deterministic tier — see D14. Bounded the same way S2_llm's batch prompt is.
LIVE_FALLBACK_MAX_TOKENS = 250
LIVE_FALLBACK_MAX_ITEMS = 10

# --- pivot persona (Part B) --------------------------------------------------
PIVOT_MAX_TOKENS = 80
PIVOT_MAX_CHARS = 200

# Small curated pool for the seeded_evergreen path — approachable, cheap,
# never sensitive/ubiquitous. Picked by consideration_cost at query time, this
# list only bounds WHICH L1s are eligible so a brand-new persona's first pivot
# never lands on something obscure or expensive.
EVERGREEN_L1S = ("Grocery & staples", "Snacks & munchies", "Beverages",
                 "Household essentials", "Pop culture & fandom")
