"""
Query Classifier
================
Classifies inbound guest messages into one of six intent categories
using a keyword + pattern matching approach.

Design decision: I chose rule-based classification over an LLM call
for two reasons:
  1. Speed — avoids an extra API round-trip on every request.
  2. Determinism — classification rules are explicit, auditable, and
     easy to extend without retraining a model.

A future improvement would be to use embeddings-based similarity
against labelled examples, which would handle edge cases better.
"""

import re
from typing import Literal

QueryType = Literal[
    "pre_sales_availability",
    "pre_sales_pricing",
    "post_sales_checkin",
    "special_request",
    "complaint",
    "general_enquiry",
]

# ── Keyword signal maps ───────────────────────────────────────────────────────
# Each entry is (pattern_list, query_type).
# Rules are evaluated in ORDER — first match wins.
# More specific patterns come before generic ones.

RULES: list[tuple[list[str], QueryType]] = [
    # Complaints — check first, they carry urgency
    (
        [
            r"\bnot working\b", r"\bbroken\b", r"\bunacceptable\b",
            r"\brefund\b", r"\bcomplaint\b", r"\bdisappointed\b",
            r"\bno hot water\b", r"\bno water\b", r"\bno ac\b",
            r"\bnot happy\b", r"\bfrustrat\b", r"\bterrible\b",
            r"\bawful\b", r"\bdirty\b", r"\bpoor\b",
        ],
        "complaint",
    ),
    # Special requests
    (
        [
            r"\bearli(er)? check.?in\b", r"\blate check.?out\b",
            r"\bairport transfer\b", r"\bpick.?up\b", r"\bdrop.?off\b",
            r"\bwheelchair\b", r"\bspecial.*request\b", r"\barrange\b",
            r"\bdecorat\b", r"\bcelebrat\b", r"\banniversary\b",
            r"\bbaby cot\b", r"\bhigh chair\b",
        ],
        "special_request",
    ),
    # Post-sales check-in info
    (
        [
            r"\bcheck.?in time\b", r"\bcheck.?out time\b",
            r"\bwifi\b", r"\bpassword\b", r"\bhow do (i|we) get\b",
            r"\bdirections\b", r"\bcaretaker\b", r"\bcontact\b",
            r"\bpool.*heat\b", r"\bhow.*access\b", r"\bkey\b",
            r"\bparking\b.*\bhow\b",
        ],
        "post_sales_checkin",
    ),
    # Availability
    (
    [
        r"\bavailab\b", r"\bfrom .* to\b", r"\bfrom.*to\b",
        r"\b\d{1,2}[\s\-/]\w+\b",
        r"\bopen\b", r"\bbook\b", r"\breserv\b", r"\bfree\b.*\bdate\b",
        r"\bdates?\b", r"\bapril\b", r"\bmay\b", r"\bjune\b",
        r"\bjuly\b", r"\baugust\b", r"\bseptember\b",
    ],
    "pre_sales_availability",
    ),
    # Pricing
    (
        [
            r"\brate\b", r"\bprice\b", r"\bcost\b", r"\bhow much\b",
            r"\btariff\b", r"\bcharge\b", r"\bper night\b",
            r"\bweekend rate\b", r"\bdiscount\b", r"\boffer\b",
        ],
        "pre_sales_pricing",
    ),
  
]

# Fallback
DEFAULT_TYPE: QueryType = "general_enquiry"


def classify_query(message: str) -> QueryType:
    """
    Classify a guest message into a query type.

    Args:
        message: Raw message text from the guest.

    Returns:
        One of the six defined QueryType values.
    """
    text = message.lower()

    for patterns, query_type in RULES:
        for pattern in patterns:
            if re.search(pattern, text):
                return query_type

    return DEFAULT_TYPE
