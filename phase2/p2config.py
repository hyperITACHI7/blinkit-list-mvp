"""Phase 2 configuration. Reuses Phase 0/1 wiring rather than duplicating it."""

from __future__ import annotations

import sys
from pathlib import Path

PHASE2_DIR = Path(__file__).resolve().parent
MVP_DIR = PHASE2_DIR.parent
BUILD_DIR = MVP_DIR / "build"

# Phase 2 imports Phase 1's config, db and — critically — resolve.py, which
# is already the threshold-gated matcher C1 requires. Re-implementing it here
# would mean two resolvers drifting apart.
if str(BUILD_DIR) not in sys.path:
    sys.path.insert(0, str(BUILD_DIR))

DATA = PHASE2_DIR / "data"

# --- agreement gate thresholds (§6.5) --------------------------------------
# Tuned against the gold set, not guessed. Raising AUTO_ACCEPT_SIM shrinks the
# auto-accepted band and grows the review queue — the trade the architecture
# describes as "token spend for accuracy", here "review time for precision".
AUTO_ACCEPT_SIM = 0.62      # single-source embedding needs at least this
STRENGTH_CORE = 0.60        # >= this is a CORE item; below is optional
UBIQUITY_CUTOFF = 0.40      # leaf in >40% of occasions -> ubiquitous (2.3)
CORE_RECALL_BAR = 0.75      # occasion below this is NOT servable (§6.7)

# S2 batching. Offline, one-time, cached — never called on a page load.
S2_BATCH = 8
