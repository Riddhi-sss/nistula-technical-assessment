"""
Confidence Scoring
==================
Computes a confidence score (0.0 – 1.0) for a drafted AI reply.

SCORING LOGIC
─────────────
I treat confidence as a function of two things:

1. Query type risk (base score)
   Some query types are inherently riskier to auto-send than others.
   A general enquiry about parking is low-risk. A complaint where
   we are discussing refunds is high-risk — a human should always own it.

   Base scores by query type:
   - general_enquiry        → 0.90  (factual, low stakes)
   - post_sales_checkin     → 0.88  (factual, guest already booked)
   - pre_sales_availability → 0.85  (factual if context is current)
   - pre_sales_pricing      → 0.80  (financial info, must be accurate)
   - special_request        → 0.70  (needs operational coordination)
   - complaint              → 0.40  (always escalate; human must own this)

2. Reply quality signals (modifiers applied to base score)
   We inspect the drafted reply for signals that it is complete and
   grounded in the property context:

   +0.05  Reply references the guest by name (personalised)
   +0.05  Reply contains a specific number / date (concrete, not vague)
   -0.10  Reply is very short (< 30 words) — likely incomplete
   -0.15  Reply contains hedge phrases ("I'm not sure", "I think",
          "I don't know", "please contact") — Claude is uncertain
   -0.20  Reply contains "I cannot" or "I don't have" — missing context

Final score is clamped to [0.05, 0.97].
Complaints are hard-capped at 0.55 so they always land in escalate.

This logic is intentionally transparent and auditable. Every deduction
has a clear reason that a non-technical team member could understand.
"""

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from main import UnifiedMessage

# ── Base scores by query type ─────────────────────────────────────────────────
BASE_SCORES: dict[str, float] = {
    "general_enquiry": 0.90,
    "post_sales_checkin": 0.88,
    "pre_sales_availability": 0.85,
    "pre_sales_pricing": 0.80,
    "special_request": 0.70,
    "complaint": 0.40,
}

# ── Hedge / uncertainty phrases ───────────────────────────────────────────────
HEDGE_PATTERNS = [
    r"\bi'?m not sure\b",
    r"\bi think\b",
    r"\bi don'?t know\b",
    r"\bplease contact\b",
    r"\byou (may|might) want to\b",
    r"\bi cannot\b",
    r"\bi don'?t have\b",
    r"\bunable to\b",
    r"\bi'?m unable\b",
]


def compute_confidence(unified, reply: str) -> float:
    """
    Compute confidence score for a drafted reply.

    Args:
        unified: The UnifiedMessage object (for query_type and guest_name).
        reply:   The drafted reply string from Claude.

    Returns:
        Float in [0.05, 0.97].
    """
    query_type = unified.query_type
    guest_name = unified.guest_name

    # ── Base score ────────────────────────────────────────────────────────────
    score = BASE_SCORES.get(query_type, 0.75)

    reply_lower = reply.lower()
    reply_words = len(reply.split())

    # ── Positive signals ──────────────────────────────────────────────────────

    # Personalisation — reply uses the guest's first name
    first_name = guest_name.split()[0].lower() if guest_name else ""
    if first_name and first_name in reply_lower:
        score += 0.05

    # Concreteness — reply contains a number or specific date
    if re.search(r"\b\d+\b", reply):
        score += 0.05

    # ── Negative signals ──────────────────────────────────────────────────────

    # Very short reply — likely incomplete
    if reply_words < 30:
        score -= 0.10

    # Hedge phrases — model is uncertain
    for pattern in HEDGE_PATTERNS:
        if re.search(pattern, reply_lower):
            score -= 0.15
            break  # Only penalise once even if multiple hedges

    # Hard cap for complaints — always routes to escalate
    if query_type == "complaint":
        score = min(score, 0.55)

    # Clamp to valid range
    return round(max(0.05, min(0.97, score)), 2)
