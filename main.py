"""
Nistula Guest Message Handler
==============================
A FastAPI backend that receives guest messages from multiple channels,
normalises them into a unified schema, classifies query intent,
generates AI-drafted replies via Claude, and returns a confidence score.

Author: Hridhima Srivastava
Assessment: Nistula Summer Technology Internship 2026
"""

import os
import uuid
import logging
from datetime import datetime
from typing import Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

import anthropic
from dotenv import load_dotenv

from classifier import classify_query
from confidence import compute_confidence
from context import build_system_prompt, PROPERTY_CONTEXT

load_dotenv()

# ── Logging ──────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger(__name__)

# ── App ───────────────────────────────────────────────────────────────────────
app = FastAPI(
    title="Nistula Guest Message Handler",
    description="AI-powered guest messaging backend for Nistula villas",
    version="1.0.0",
)

# ── Claude client ─────────────────────────────────────────────────────────────
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
if not ANTHROPIC_API_KEY:
    raise RuntimeError("ANTHROPIC_API_KEY not set in environment")

# client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
# ── Valid sources ─────────────────────────────────────────────────────────────
VALID_SOURCES = {"whatsapp", "booking_com", "airbnb", "instagram", "direct"}


# ── Request / Response models ─────────────────────────────────────────────────
class InboundMessage(BaseModel):
    source: str = Field(..., description="Channel: whatsapp | booking_com | airbnb | instagram | direct")
    guest_name: str = Field(..., description="Full name of the guest")
    message: str = Field(..., description="Raw message text from guest")
    timestamp: str = Field(..., description="ISO 8601 timestamp")
    booking_ref: Optional[str] = Field(None, description="Reservation reference if known")
    property_id: Optional[str] = Field(None, description="Villa / property identifier")


class UnifiedMessage(BaseModel):
    message_id: str
    source: str
    guest_name: str
    message_text: str
    timestamp: str
    booking_ref: Optional[str]
    property_id: Optional[str]
    query_type: str


class MessageResponse(BaseModel):
    message_id: str
    query_type: str
    drafted_reply: str
    confidence_score: float
    action: str


# ── Action routing ────────────────────────────────────────────────────────────
def determine_action(confidence: float, query_type: str) -> str:
    """
    Route the drafted reply based on confidence score and query type.
    Complaints always escalate regardless of confidence — a human must own this.
    """
    if query_type == "complaint":
        return "escalate"
    if confidence >= 0.85:
        return "auto_send"
    if confidence >= 0.60:
        return "agent_review"
    return "escalate"


# ── Core handler ──────────────────────────────────────────────────────────────
def normalise_message(payload: InboundMessage) -> UnifiedMessage:
    """Normalise raw inbound payload into the unified schema."""
    query_type = classify_query(payload.message)
    return UnifiedMessage(
        message_id=str(uuid.uuid4()),
        source=payload.source,
        guest_name=payload.guest_name,
        message_text=payload.message,
        timestamp=payload.timestamp,
        booking_ref=payload.booking_ref,
        property_id=payload.property_id,
        query_type=query_type,
    )


def draft_reply(unified: UnifiedMessage) -> tuple[str, float]:
    """
    Send the unified message to Claude and get a drafted reply.
    Returns (reply_text, confidence_score).
    """
    system_prompt = build_system_prompt(unified)

    user_message = (
        f"Guest: {unified.guest_name}\n"
        f"Channel: {unified.source}\n"
        f"Query type: {unified.query_type}\n"
        f"Booking ref: {unified.booking_ref or 'Not provided'}\n"
        f"Property: {unified.property_id or 'Not specified'}\n\n"
        f"Message:\n{unified.message_text}"
    )

    logger.info(f"[{unified.message_id}] Calling Claude for query_type={unified.query_type}")
    
    response = client.messages.create(
    model="claude-sonnet-4-20250514",
    max_tokens=512,
    system=system_prompt,
    messages=[{"role": "user", "content": user_message}],
)
    reply_text = response.content[0].text.strip()

    confidence = compute_confidence(unified, reply_text)
    logger.info(f"[{unified.message_id}] Reply drafted. confidence={confidence:.2f}")
    return reply_text, confidence


# ── Webhook endpoint ──────────────────────────────────────────────────────────
@app.post("/webhook/message", response_model=MessageResponse)
async def handle_message(payload: InboundMessage):
    """
    Main webhook endpoint. Accepts a raw guest message, normalises it,
    classifies intent, drafts an AI reply, and returns a structured response.
    """
    # Validate source
    if payload.source not in VALID_SOURCES:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid source '{payload.source}'. Must be one of: {sorted(VALID_SOURCES)}",
        )

    # Validate message is not empty
    if not payload.message.strip():
        raise HTTPException(status_code=422, detail="Message text cannot be empty")

    try:
        # Step 1 — Normalise
        unified = normalise_message(payload)
        logger.info(f"[{unified.message_id}] Normalised. query_type={unified.query_type}")

        # Step 2 — Draft reply via Claude
        drafted_reply, confidence_score = draft_reply(unified)

        # Step 3 — Determine action
        action = determine_action(confidence_score, unified.query_type)

        return MessageResponse(
            message_id=unified.message_id,
            query_type=unified.query_type,
            drafted_reply=drafted_reply,
            confidence_score=round(confidence_score, 2),
            action=action,
        )
    

    except anthropic.APIConnectionError:
        logger.error("Claude API connection failed")
        raise HTTPException(status_code=503, detail="AI service temporarily unavailable. Please retry.")
    except anthropic.RateLimitError:
        logger.error("Claude API rate limit hit")
        raise HTTPException(status_code=429, detail="Rate limit reached. Please retry in a moment.")
    except anthropic.APIStatusError as e:
        logger.error(f"Claude API error: {e.status_code} — {e.message}")
        raise HTTPException(status_code=502, detail="AI service returned an error.")
    except Exception as e:
        logger.exception(f"Unexpected error: {e}")
        raise HTTPException(status_code=500, detail="Internal server error.")

# ── Health check ──────────────────────────────────────────────────────────────
@app.get("/health")
async def health():
    return {"status": "ok", "timestamp": datetime.utcnow().isoformat()}


# ── Global error handler ──────────────────────────────────────────────────────
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.exception(f"Unhandled exception on {request.url}: {exc}")
    return JSONResponse(
        status_code=500,
        content={"detail": "An unexpected error occurred. Please try again."},
    )
