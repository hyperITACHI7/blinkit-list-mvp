"""Phase 9 configuration. Reuses Phase 0/1/4 wiring rather than duplicating it."""

from __future__ import annotations

import sys
from pathlib import Path

PHASE9_DIR = Path(__file__).resolve().parent
MVP_DIR = PHASE9_DIR.parent

for p in (MVP_DIR / "build", MVP_DIR / "phase4"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
