"""WSGI entry point for the deployed app.

`phase4/app.py` applies every phase's schema in `preflight()` — but only
under `if __name__ == "__main__"`, which gunicorn never executes. Without
this shim a deployment would boot a web server against a database with no
tables and fail on the first request instead of at startup.

Failing loudly here is deliberate: a deploy that cannot reach Postgres
should stop, not serve 500s.

    gunicorn wsgi:app --bind 0.0.0.0:$PORT
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "phase4"))

from app import app, preflight  # noqa: E402

if not preflight():
    raise SystemExit(
        "[wsgi] preflight failed — the database is unreachable or the "
        "schema could not be applied. Check DATABASE_URL."
    )

__all__ = ["app"]
