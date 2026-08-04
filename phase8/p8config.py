"""Phase 8 configuration. Reuses Phase 0/1/2/3/6/7 wiring rather than duplicating it."""

from __future__ import annotations

import sys
from pathlib import Path

PHASE8_DIR = Path(__file__).resolve().parent
MVP_DIR = PHASE8_DIR.parent
DATA = PHASE8_DIR / "data"

for p in (MVP_DIR / "build", MVP_DIR / "phase2", MVP_DIR / "phase3",
         MVP_DIR / "phase6", MVP_DIR / "phase7"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
