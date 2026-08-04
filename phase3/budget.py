"""Budget parsing — edgecaseMVP.md 3.4.

The constrained-optimisation framing is what earns the user's acceptance of
the system's choices: "these fit Rs 1500" is an answer, where an unconstrained
recommendation has none. If the constraint is misparsed the whole framing
collapses — and silently reading "1.5k" as 1 would be catastrophic AND
invisible.

So: a deterministic parser with an explicit no-budget path, and **parse
failure asks rather than guesses.** Never infer a number.

    parse_budget("birthday party, Rs1500")  -> Budget(1500, "Rs1500")
    parse_budget("birthday party")          -> Budget(None, None)      no budget
    parse_budget("party under 2k")          -> Budget(2000, "2k")
    parse_budget("party for 1.5 lakh???")   -> Budget(None, None, ask=True)
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Ordered: the most specific pattern must win. "1.5k" has to match before a
# bare "1" is picked out of it.
_PATTERNS = [
    # 1.5k / 2 k / 1.5K
    (re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s*k\b", re.I), 1_000),
    # 1.5 lakh / 2lakh / 1 lac
    (re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s*(?:lakh|lac)\b", re.I), 100_000),
    # Rs 1500 / rs.1500 / INR 1500 / 1500 rupees / bare 1500
    (re.compile(r"(?:rs\.?|inr|₹)\s*(\d[\d,]*(?:\.\d+)?)", re.I), 1),
    (re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(?:rupees|rs\b)", re.I), 1),
    (re.compile(r"(?<![\w.])(\d[\d,]*(?:\.\d+)?)(?![\w.])"), 1),
]

# Words that signal a budget is intended, so a failed parse should ASK rather
# than silently proceed with no constraint.
_INTENT = re.compile(
    r"\b(budget|under|below|within|upto|up to|around|about|max|maximum|"
    r"less than|not more than|rs|inr|rupees|₹)\b", re.I)

MIN_SANE = 10          # Rs 10 — below this the "budget" is almost certainly a
MAX_SANE = 500_000     # quantity ("2 kg"), not money.


@dataclass(frozen=True)
class Budget:
    rupees: int | None          # None = no budget stated
    raw: str | None             # what was matched, for display
    ask: bool = False           # True = intent detected but unparseable; ASK

    @property
    def paise(self) -> int | None:
        return None if self.rupees is None else self.rupees * 100

    @property
    def stated(self) -> bool:
        return self.rupees is not None

    def __str__(self) -> str:
        if self.ask:
            return "Budget(ASK — intent detected, no parseable amount)"
        if not self.stated:
            return "Budget(none stated)"
        return f"Budget(Rs {self.rupees:,} from {self.raw!r})"


def parse_budget(text: str) -> Budget:
    """Extract a budget from free text. Never guesses."""
    if not text:
        return Budget(None, None)

    # Quantities are not budgets. "2 kg atta" must not yield Rs 2.
    cleaned = re.sub(
        r"\b\d+(?:\.\d+)?\s*(kg|g|gm|gms|ml|l|ltr|litre|liter|pack|packs|"
        r"pc|pcs|piece|pieces|dozen|kilo|kilos)\b", " ", text, flags=re.I)

    for pattern, multiplier in _PATTERNS:
        m = pattern.search(cleaned)
        if not m:
            continue
        raw = m.group(0).strip()
        try:
            value = float(m.group(1).replace(",", ""))
        except ValueError:
            continue
        rupees = int(round(value * multiplier))
        if MIN_SANE <= rupees <= MAX_SANE:
            return Budget(rupees, raw)
        # Out of sane range — treat as not-a-budget rather than accepting a
        # number that would silently distort every downstream decision.
        break

    if _INTENT.search(text):
        # The user clearly meant to state a budget and we could not read it.
        # Asking is the only safe move; inferring is the failure mode.
        return Budget(None, None, ask=True)

    return Budget(None, None)


def strip_budget(text: str) -> str:
    """Remove the budget fragment so the remainder can resolve to an occasion."""
    out = text
    for pattern, _ in _PATTERNS:
        out = pattern.sub(" ", out)
    out = re.sub(r"\b(budget|under|below|within|upto|up to|around|about|max|"
                 r"maximum|rs\.?|inr|rupees|₹|for)\b", " ", out, flags=re.I)
    return " ".join(out.split()).strip(" ,-")


if __name__ == "__main__":
    for t in ["birthday party, ₹1500", "birthday party", "party under 2k",
              "weekly groceries around Rs 800", "rajma for 4 people",
              "party budget hmm", "2 kg atta", "chole under 1.5 lakh"]:
        b = parse_budget(t)
        print(f"{t!r:38} -> {b}   remainder={strip_budget(t)!r}")
