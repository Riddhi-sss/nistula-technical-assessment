"""
Property Context & System Prompt Builder
=========================================
Centralises all property knowledge and constructs the Claude system prompt.

Design decision: Property context lives here as a dict rather than a
database call. In production this would be fetched from PostgreSQL by
property_id, allowing the platform to serve multiple villas dynamically.
For this assessment, one villa is hardcoded as the mock context.
"""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from main import UnifiedMessage

# ── Mock property database ────────────────────────────────────────────────────
PROPERTY_CONTEXT: dict[str, dict] = {
    "villa-b1": {
        "name": "Villa B1",
        "location": "Assagao, North Goa",
        "bedrooms": 3,
        "max_guests": 6,
        "private_pool": True,
        "check_in": "2:00 PM",
        "check_out": "11:00 AM",
        "base_rate": "INR 18,000 per night (up to 4 guests)",
        "extra_guest_rate": "INR 2,000 per night per additional guest",
        "wifi_password": "Nistula@2024",
        "caretaker_hours": "8:00 AM to 10:00 PM",
        "chef_on_call": True,
        "chef_note": "Pre-booking required",
        "availability_note": "Available April 20–24",
        "cancellation_policy": "Free cancellation up to 7 days before check-in",
    }
}

# Fallback for unknown properties
DEFAULT_PROPERTY = PROPERTY_CONTEXT["villa-b1"]


# ── Query-type specific guidance ──────────────────────────────────────────────
QUERY_GUIDANCE: dict[str, str] = {
    "pre_sales_availability": (
        "The guest is asking about availability. Answer directly using the availability "
        "information provided. If the dates are available, say so warmly and offer to help "
        "them complete the booking. Do not make up availability for dates not in context."
    ),
    "pre_sales_pricing": (
        "The guest is asking about pricing. Provide exact rates from the property context. "
        "Calculate the total if they have given specific guest count and nights. "
        "Be transparent and clear — never round or approximate financial figures."
    ),
    "post_sales_checkin": (
        "The guest has booked and needs logistical information. Provide check-in time, "
        "WiFi password, caretaker contact, or other operational details as relevant. "
        "Be warm — they are about to arrive."
    ),
    "special_request": (
        "The guest has a special request. Acknowledge it warmly, confirm what you can, "
        "and flag clearly if it needs to be arranged (e.g. airport transfer, chef booking). "
        "Do not promise things that are not in the property context."
    ),
    "complaint": (
        "The guest is unhappy. This is the most important message type. "
        "Acknowledge the problem first — do not jump to solutions. "
        "Express genuine empathy. Do not be defensive. Offer an immediate action "
        "(caretaker visit, call) and assure them a human will follow up. "
        "Do not offer refunds — a human must decide that."
    ),
    "general_enquiry": (
        "The guest has a general question. Answer it using property context. "
        "If the answer is not in the context, say so honestly rather than guessing. "
        "Keep the tone friendly and helpful."
    ),
}


def get_property(property_id: str | None) -> dict:
    """Return property context dict for a given property_id."""
    if not property_id:
        return DEFAULT_PROPERTY
    return PROPERTY_CONTEXT.get(property_id.lower(), DEFAULT_PROPERTY)


def format_property_context(prop: dict) -> str:
    """Format property context as a clean text block for the system prompt."""
    chef_info = (
        f"Chef on call: Yes ({prop['chef_note']})"
        if prop.get("chef_on_call")
        else "Chef on call: No"
    )
    pool_info = "Private pool: Yes" if prop.get("private_pool") else "Private pool: No"

    return f"""
PROPERTY INFORMATION
────────────────────
Property: {prop['name']}, {prop['location']}
Bedrooms: {prop['bedrooms']} | Max guests: {prop['max_guests']}
{pool_info}
Check-in: {prop['check_in']} | Check-out: {prop['check_out']}
Base rate: {prop['base_rate']}
Extra guest: {prop['extra_guest_rate']}
WiFi password: {prop['wifi_password']}
Caretaker: {prop['caretaker_hours']}
{chef_info}
Availability: {prop['availability_note']}
Cancellation policy: {prop['cancellation_policy']}
""".strip()


def build_system_prompt(unified) -> str:
    """
    Build the full Claude system prompt for a given unified message.
    Combines role definition, property context, and query-specific guidance.
    """
    prop = get_property(unified.property_id)
    prop_text = format_property_context(prop)
    guidance = QUERY_GUIDANCE.get(unified.query_type, QUERY_GUIDANCE["general_enquiry"])

    return f"""You are the AI guest communication assistant for Nistula, a luxury villa brand in Goa.

Your role is to draft warm, professional, and accurate replies to guest messages.
You represent the Nistula brand — every reply should feel personal, not templated.

BRAND VOICE
───────────
- Warm but professional. Not overly formal, not casual.
- Address the guest by their first name.
- Be specific — use actual numbers, times, and names from the context.
- Never invent information not in the property context.
- Keep replies concise: 3–5 sentences unless the query demands more.

{prop_text}

QUERY TYPE: {unified.query_type.upper()}
GUIDANCE FOR THIS QUERY TYPE
─────────────────────────────
{guidance}

Draft only the reply message itself. Do not include subject lines, labels, or meta-commentary.
Do not start with "Dear" — use a natural greeting like "Hi [Name]!" or "Hey [Name],".
"""
