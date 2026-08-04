"""Phase 3 — apply schema, seed personas, build the copy cache.

    python run_phase3.py             # full
    python run_phase3.py --offline   # no Groq (templates only)
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

import p3config  # noqa: F401
from db import get_conn

HERE = Path(__file__).resolve().parent
SCHEMA = HERE / "schema_phase3.sql"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true")
    args = ap.parse_args()

    print("MVP Phase 3 — engine")

    with get_conn() as conn:
        leaves, = conn.execute("SELECT count(*) FROM leaf").fetchone()
        try:
            occ, = conn.execute(
                "SELECT count(*) FROM occasion WHERE servable").fetchone()
        except Exception:
            occ = 0
        if leaves == 0 or occ == 0:
            print(f"  FAIL  Phase 3 needs Phase 1 (leaves={leaves}) and "
                  f"Phase 2 (servable occasions={occ}).")
            return 1
        conn.execute(SCHEMA.read_text(encoding="utf-8"))
        print(f"  schema applied · {leaves} leaves · {occ} servable occasions\n")

    py = sys.executable
    for script, extra in (("personas.py", []),
                          ("copy_layer.py", ["--offline"] if args.offline else [])):
        rc = subprocess.call([py, str(HERE / script), *extra], cwd=str(HERE))
        if rc != 0:
            print(f"  FAIL  {script} exited {rc}")
            return rc
        print()

    print("Phase 3 built. Next: python verify_phase3.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
