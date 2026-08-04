"""Phase 6 configuration."""

from __future__ import annotations

import sys
from pathlib import Path

PHASE6_DIR = Path(__file__).resolve().parent
MVP_DIR = PHASE6_DIR.parent
for p in (MVP_DIR / "build", MVP_DIR / "phase2", MVP_DIR / "phase3"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

# How many prior turns the classifier is shown. Small on purpose: the model's
# only job is to label ONE message, and a long window mostly gives it more
# chances to drift onto something the user said three turns ago.
CHAT_CONTEXT_TURNS = 4

# The model gets one short call per message. Chat cannot be pre-generated the
# way nudge copy was, so this is the first live-request model call in the
# project — see README for what that changes and what it does not.
CHAT_MAX_TOKENS = 300
