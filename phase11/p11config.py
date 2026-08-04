"""Phase 11 configuration. Reuses Phase 0/1/6 wiring rather than duplicating it."""

from __future__ import annotations

import sys
from pathlib import Path

PHASE11_DIR = Path(__file__).resolve().parent
MVP_DIR = PHASE11_DIR.parent

for p in (MVP_DIR / "build", MVP_DIR / "phase2", MVP_DIR / "phase3",
          MVP_DIR / "phase4", MVP_DIR / "phase6", MVP_DIR / "phase7",
          MVP_DIR / "phase8", MVP_DIR / "phase10"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
