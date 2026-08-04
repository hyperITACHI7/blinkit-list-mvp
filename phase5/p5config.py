"""Phase 5 configuration."""

from __future__ import annotations

import sys
from pathlib import Path

PHASE5_DIR = Path(__file__).resolve().parent
MVP_DIR = PHASE5_DIR.parent
for p in (MVP_DIR / "build", MVP_DIR / "phase2", MVP_DIR / "phase3"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

DATA = PHASE5_DIR / "data"

# edgecaseMVP.md 5.1 — "Count the available strings BEFORE designing the metric
# around them." If fewer than this many REAL strings exist, the metric must be
# supplemented with deterministic perturbations of catalogue names, and the two
# sub-samples reported SEPARATELY because perturbed strings are synthetic and a
# weaker claim.
MIN_REAL_STRINGS = 60
TARGET_STRINGS = 120
