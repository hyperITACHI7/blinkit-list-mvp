"""Phase 3 configuration. Reuses Phase 0/1/2 wiring rather than duplicating it."""

from __future__ import annotations

import sys
from pathlib import Path

PHASE3_DIR = Path(__file__).resolve().parent
MVP_DIR = PHASE3_DIR.parent
BUILD_DIR = MVP_DIR / "build"
PHASE2_DIR = MVP_DIR / "phase2"

for p in (BUILD_DIR, PHASE2_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

# --- ranking (§7.4) --------------------------------------------------------
NOVELTY_BONUS = 1.6        # x this if the leaf's PARENT is untouched by the user
MIN_STRENGTH = 0.45        # edgecase 4.5 — a floor so suggestions are not trivial

# --- breadth quota (§7.4, implementable only via suggestion_log — 3.3) -----
QUOTA_K = 2                # at most K of every M suggestions may share a
QUOTA_M = 5                # parent the user already buys from

# --- copy layer (§7.5) -----------------------------------------------------
COPY_MAX_CHARS = 80
REASON_CODES = ("occasion_gap", "never_tried")
