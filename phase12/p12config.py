"""Phase 12 configuration. Reuses Phase 0/1/3/6/7/10 wiring rather than duplicating it."""

from __future__ import annotations

import sys
from pathlib import Path

PHASE12_DIR = Path(__file__).resolve().parent
MVP_DIR = PHASE12_DIR.parent

for p in (MVP_DIR / "build", MVP_DIR / "phase2", MVP_DIR / "phase3",
          MVP_DIR / "phase6", MVP_DIR / "phase7", MVP_DIR / "phase10",
          MVP_DIR / "phase11"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

# --- the need engine ---------------------------------------------------------
# One structured call. Bounded the same way phase7's LIVE_FALLBACK is: the
# budget is per-turn, and a turn that overruns falls back rather than retries.
NEED_MAX_TOKENS = 700
NEED_MAX_GROUPS = 6          # more than this is a wall of products, not an answer
NEED_MAX_CONCEPTS = 5        # per group
NEED_HISTORY_TURNS = 4       # what "anything else?" is allowed to see

# --- retrieval ---------------------------------------------------------------
# Per concept. Small on purpose: diversity comes from having MANY concepts,
# not from a deep result list on one of them (§13).
RETRIEVE_PER_CONCEPT = 4
# Per need group, after merge. What actually reaches the shopper.
RETRIEVE_PER_GROUP = 3
# Hard ceiling across the whole answer. §14 — do not overwhelm with 40 items.
RETRIEVE_TOTAL_CAP = 14

# Lexical floors. The FTS rank and the trigram similarity are different
# scales, so they get different floors; both are deliberately higher than
# build/resolve.py's TRIGRAM_FLOOR because a concept the MODEL invented is a
# weaker signal than a phrase a shopper typed (same reasoning as
# phase7/live_suggest.py's exact/synonym-only rule).
#
# These were tuned against real output, not guessed. At FTS_FLOOR=0.05 /
# TRIGRAM=0.34 the pipeline returned: "screen cleaner" -> Toilet cleaner,
# "cable ties" -> USB cable, "battery saver app" -> AA batteries, "gift wrap"
# -> Scissors. Every one is a single shared token or a shared character run
# doing the work — §30's keyword hijacking, arriving through the inferred
# tiers instead of the authored ones.
FTS_FLOOR = 0.08

# 0.55, measured. similarity() between a concept and a generic_type, for
# pairs picked as known-good and known-bad before the number was looked at:
#
#   BAD   battery saver app / aa batteries              0.29   (0.45 after fold)
#   BAD   screen cleaner    / toilet cleaner            0.36
#   BAD   cable ties        / usb cable                 0.40
#   BAD   gift wrap         / scissors                  0.00
#   GOOD  tooth brush       / toothbrush                0.64
#   GOOD  shampo            / shampoo                   0.67
#   GOOD  microfibre cloth  / microfibre cleaning cloth 0.71
#   GOOD  mosquito repelent / mosquito repellent        0.85
#
# The two groups separate cleanly with a gap between 0.45 and 0.64, which is
# the opposite of what the embedding tier showed when it was measured (D3:
# wrong matches scoring HIGHER than right ones, no separating threshold). That
# gap is why this tier is kept and that one is not.
#
# What the same measurement also shows is what this tier is NOT for:
# `noodel / instant noodles` scores 0.21 and `car charger / car power adapter`
# 0.22 — both genuinely related, neither reachable by character similarity.
# Trigram here is a typo net and nothing more; semantic bridging is the FTS
# tier's job, and those two are found by it and by the exact tier respectively.
ENRICH_TRIGRAM_FLOOR = 0.55

# Score weights for merging the tiers. Exact taxonomy identity always wins;
# inferred enrichment metadata is a hint and is scored as one.
TIER_WEIGHTS = {
    "exact": 1.00,
    "synonym": 0.95,
    "enrich_alias": 0.80,
    "enrich_fts": 0.68,
    "enrich_trigram": 0.60,
    "broadened": 0.55,
}

# How much of a tier's score is fixed by the tier, and how much is earned by
# match quality: score = weight * (QUALITY_FLOOR + (1-QUALITY_FLOOR) * q).
#
# This started at 0.75, which left each tier a band ~25% of its weight wide —
# too narrow for KEEP_FLOOR to discriminate INSIDE a tier, so a barely-matching
# FTS hit scored almost the same as a perfect one and both survived. At 0.55
# the bands overlap the floor, so quality decides admission rather than just
# ordering. That is what makes a weak match get dropped instead of ranked last.
QUALITY_FLOOR = 0.55

# Below this, a retrieved leaf is not worth showing. This is the floor that
# makes "gracefully return nothing" reachable (§21) — without it, every
# ranking returns its top row no matter how bad.
#
# Resulting admission thresholds, given the weights above:
#   exact / synonym / enrich_alias   always admitted
#   enrich_fts                       needs q >= 0.25
#   enrich_trigram                   needs similarity >= ~0.44
#   broadened                        needs q >= 0.60
# Broadening therefore has a real but narrow band: it can rescue a query, and
# it cannot rescue a bad one. That is §31's stopping rule, as arithmetic.
KEEP_FLOOR = 0.45

# --- broadening --------------------------------------------------------------
# §31. Ordered, and it STOPS. Parent-category broadening is allowed only when
# the concept already matched something in that category — otherwise "spider
# man action figure" broadens to "everything we stock".
BROADEN_MAX_STEPS = 3

# --- off-topic commerce association -----------------------------------------
ASSOCIATE_MAX_TOKENS = 300
ASSOCIATE_MAX_CONCEPTS = 6
# §18 — the three bands. A pitch is made only at HIGH/MEDIUM, and only when a
# product actually cleared KEEP_FLOOR. LOW never forces one.
RELEVANCE_HIGH = 0.70
RELEVANCE_MEDIUM = 0.40
# A MEDIUM topic needs a genuinely good catalogue hit to earn its bridge line;
# a HIGH one (a date, a party) is already commerce, so the bar is the normal
# keep floor.
ASSOCIATE_MEDIUM_FLOOR = 0.60

# --- observability -----------------------------------------------------------
# §27. Every stage of the pipeline is recorded so a bad answer can be
# attributed to the stage that produced it instead of guessed at.
LOG_PLANS = True
