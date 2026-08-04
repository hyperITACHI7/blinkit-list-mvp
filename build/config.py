"""Phase 0 configuration — paths, environment, and the parent-project reuse points.

Architecture §4 says Phase 0 stands up *no new infrastructure*: it reuses the
Discovery Engine's running Postgres container and its single Groq key rather
than creating a second of either. This module is the one place those two
external dependencies are resolved, so a moved tree is a one-line fix here
instead of a hunt through every script.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from dotenv import dotenv_values

BUILD_DIR = Path(__file__).resolve().parent          # .../MVP/build
MVP_DIR = BUILD_DIR.parent                           # .../MVP
PROJECT_ROOT = MVP_DIR.parent                        # .../GraduationProject

# The parent project supplies the Postgres container, the .env, and the Groq
# client. Override either with an env var if the tree is relocated.
PARENT_PROJECT = Path(os.environ.get(
    "DISCOVERY_ENGINE_DIR", PROJECT_ROOT / "Discovery Engine"))
ENV_FILE = Path(os.environ.get("MVP_ENV_FILE", PARENT_PROJECT / "phase0" / ".env"))

# Schema, not database — architecture §4: "New Postgres schema `mvp` in the
# existing container (no new infrastructure)".
SCHEMA = "mvp"

# Bumped whenever the leaf taxonomy's meaning changes. Every derived row
# records the version that produced it, so a change invalidates embeddings
# and re-triggers the gold-set check rather than silently applying old
# thresholds to a changed taxonomy (edgecaseMVP.md 6.4).
TAXONOMY_VERSION = "0.1.0"

EMBEDDING_MODEL = "all-MiniLM-L6-v2"
EMBEDDING_DIM = 384

# Classification and structured extraction must be deterministic. The parent
# project measured the same batch flipping labels between identical calls
# until temperature was pinned, which silently inflated its apparent error
# rate for weeks (phase0/llm/groq_client.py docstring).
GROQ_TEMPERATURE = 0.0


def _fail(msg: str) -> None:
    raise SystemExit(f"[config] {msg}")


# Real environment first, .env second. Locally the .env is the only source
# and nothing changes; deployed (Render, or any container) there IS no parent
# project and no .env file, so the process environment has to be able to
# supply everything on its own. This used to SystemExit at import time if the
# file was missing, which made the app impossible to run anywhere but this
# one machine.
ENV = {**dotenv_values(ENV_FILE)} if ENV_FILE.exists() else {}


def env(name: str, default: str = "") -> str:
    """os.environ wins; the .env is the local-dev fallback."""
    return os.environ.get(name) or ENV.get(name) or default


DATABASE_URL = env("DATABASE_URL")
if not DATABASE_URL:
    _fail(
        "DATABASE_URL is not set.\n"
        "        Set it in the environment (deployed), or provide the\n"
        f"        Discovery Engine .env at {ENV_FILE} (local dev).\n"
        "        Override the file's location with DISCOVERY_ENGINE_DIR or\n"
        "        MVP_ENV_FILE if that project lives elsewhere."
    )


VENDORED_LIB = MVP_DIR / "lib"


def add_parent_to_path() -> None:
    """Make `phase0.llm.groq_client` importable.

    Prefers the REAL parent project when it is on disk — imported rather than
    copied so there is exactly one rate-limiter and one key in the whole
    system (parent architecture §3.5: one API key, one account).

    Falls back to `MVP/lib`, which mirrors the same package path. A deployed
    copy has no parent directory at all, and before this the import simply
    failed there — taking every Groq-backed feature (intent classification,
    the live fallback, the pivot line) down with it. Order matters: parent
    first, so local behaviour is byte-identical and the vendored copy is only
    ever reached when there is nothing else.
    """
    parent, vendored = str(PARENT_PROJECT), str(VENDORED_LIB)
    if parent not in sys.path:
        sys.path.insert(0, parent)          # unchanged: parent keeps priority
    if vendored not in sys.path:
        sys.path.append(vendored)           # last resort, deployed only


def summary() -> str:
    return (
        f"  env file   : {ENV_FILE}\n"
        f"  database   : {DATABASE_URL.rsplit('@', 1)[-1]}\n"
        f"  schema     : {SCHEMA}\n"
        f"  taxonomy   : v{TAXONOMY_VERSION}\n"
        f"  embeddings : {EMBEDDING_MODEL} ({EMBEDDING_DIM}d)\n"
        f"  groq temp  : {GROQ_TEMPERATURE}"
    )
