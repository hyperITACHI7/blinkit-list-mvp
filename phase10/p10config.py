"""Phase 10 configuration. Reuses Phase 0/1/6/7 wiring rather than duplicating it."""

from __future__ import annotations

import sys
from pathlib import Path

PHASE10_DIR = Path(__file__).resolve().parent
MVP_DIR = PHASE10_DIR.parent

for p in (MVP_DIR / "build", MVP_DIR / "phase2", MVP_DIR / "phase3",
          MVP_DIR / "phase6", MVP_DIR / "phase7"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

# Category trigram floor. Deliberately HIGHER than resolve.py's leaf floor:
# a category answer shows a whole shelf, so a wrong one is a bigger miss
# than a wrong single item, and there are only ~25 category names to match
# against rather than 260 leaves -- a near-miss here is much more likely to
# be a genuine typo than a coincidence.
CATEGORY_TRIGRAM_FLOOR = 0.42

# Floor for the "closest shelf I do have" hint in an honest refusal. Lower
# than the resolution floor above, because a hint is allowed to be loose --
# but not zero, or an unfloored ranking answers "power tools" with "Personal
# care" and reads as the assistant not understanding the question.
NEAREST_CATEGORY_FLOOR = 0.25

# How many leaf names a browse reply names before it says "and N more".
BROWSE_MAX_NAMED = 8
