"""Early read on edgecaseMVP.md C4 — can an English-trained MiniLM see
transliterated Hindi grocery terms as related to their English names?

This is NOT the formal Phase 1.0 gate. It is a five-minute probe run during
Phase 0 to know what to expect, because C4 identified this as the riskiest
unknown in the whole build: §7.1 sells `kothmir / dhaniya / coriander`
resolving to one leaf as the proof that embeddings earn their place.

    python probe_hinglish.py

Result on 2026-07-27 (all-MiniLM-L6-v2): NOT USABLE ALONE. See README.md.
"""

import numpy as np
from sentence_transformers import SentenceTransformer

MODEL = "all-MiniLM-L6-v2"

# Does the model work at all on this task in its own language?
ENGLISH_RELATED = [
    ("coriander", "cilantro"),
    ("wheat flour", "flour"),
    ("turmeric", "turmeric powder"),
    ("rice", "basmati rice"),
]

# The case the product actually depends on.
HINGLISH = [
    ("kothmir", "coriander"),
    ("dhaniya", "coriander"),
    ("atta", "wheat flour"),
    ("haldi", "turmeric"),
    ("jeera", "cumin"),
    ("chawal", "rice"),
    ("doodh", "milk"),
    ("namak", "salt"),
]

# The noise floor. Without this the Hinglish numbers are uninterpretable —
# 0.22 means nothing until you know an unrelated pair scores 0.17.
CONTROLS = [
    ("kothmir", "battery"),
    ("atta", "shampoo"),
    ("haldi", "laptop"),
    ("doodh", "cement"),
]


def main() -> None:
    m = SentenceTransformer(MODEL)

    def sims(pairs):
        rows = []
        for a, b in pairs:
            va, vb = m.encode([a, b], normalize_embeddings=True)
            rows.append((a, b, float(np.dot(va, vb))))
        return rows

    def show(title, rows):
        print(f"\n{title}")
        for a, b, s in rows:
            print(f"   {s:5.2f}  {a} / {b}")
        vals = [s for *_, s in rows]
        print(f"   mean {np.mean(vals):.2f}   min {min(vals):.2f}   max {max(vals):.2f}")
        return rows

    eng = show("ENGLISH<->ENGLISH (does the model work at all here?)",
               sims(ENGLISH_RELATED))
    hin = show("HINGLISH<->ENGLISH (the case the product depends on)",
               sims(HINGLISH))
    ctl = show("UNRELATED CONTROLS (the noise floor)", sims(CONTROLS))

    val = lambda rows: [s for *_, s in rows]
    worst_control = max(val(ctl))
    overlap = sum(1 for s in val(hin) if s <= worst_control)
    sep = np.mean(val(hin)) - np.mean(val(ctl))

    print("\n" + "=" * 62)
    print(f"English related mean : {np.mean(val(eng)):.2f}")
    print(f"Hinglish mean        : {np.mean(val(hin)):.2f}")
    print(f"Noise floor mean     : {np.mean(val(ctl)):.2f}")
    print(f"Hinglish separation above noise: {sep:+.2f}")
    print(f"Hinglish pairs at or below the WORST control: {overlap}/{len(hin)}")
    print("VERDICT:", "USABLE" if sep > 0.25 and overlap == 0 else
          "NOT USABLE ALONE - synonyms/trigram fallback required")


if __name__ == "__main__":
    main()
