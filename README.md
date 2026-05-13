# Nistula Guest Message Handler
 
**Nistula Summer Technology Internship 2026 — Technical Assessment**
Submitted by: Hridhima Srivastava
 
---
 
## What This Is
 
A FastAPI backend that receives guest messages from WhatsApp, Booking.com, Airbnb, Instagram, and direct channels, normalises them into a unified schema, figures out what the guest is actually asking, drafts a reply via Claude, and returns it with a confidence score so the system knows whether to send it automatically or get a human involved.
 
---
 
## Project Structure
 
```
nistula-technical-assessment/
├── main.py          # FastAPI app and webhook endpoint — the entry point
├── classifier.py    # Figures out what kind of message this is
├── confidence.py    # Decides how much to trust the AI's reply
├── context.py       # Builds the prompt Claude actually receives
├── schema.sql       # Part 2 — PostgreSQL schema with design notes
├── thinking.md      # Part 3 — Written answers
├── test_webhook.py  # 5 test cases covering all query types + one edge case
├── requirements.txt
├── .env.example
└── README.md
```
 
I split it into four files instead of one big `main.py` for a simple reason — when something needs to change, you change one file, not everything. If the classification logic breaks, you go to `classifier.py`. If the prompt needs updating, you go to `context.py`. Nothing is tangled together.
 
---
 
## Setup
 
**1. Clone and install**
```bash
git clone https://github.com/Riddhi-sss/nistula-technical-assessment
cd nistula-technical-assessment
pip install -r requirements.txt
```
 
**2. Set up environment**
```bash
cp .env.example .env
# Add your ANTHROPIC_API_KEY to .env
```
 
**3. Run the server**
```bash
uvicorn main:app --reload
```
 
**4. Run tests** (open a second terminal)
```bash
python test_webhook.py
```
 
**5. Interactive API docs** — FastAPI generates this automatically
```
http://localhost:8000/docs
```
 
---
 
## How It Works
 
Every message goes through four steps in order:
 
```
Inbound webhook payload
        │
        ▼
1. Validate + Normalise
   └─ Pydantic rejects bad requests before they reach my code.
      Valid ones get a UUID and become a UnifiedMessage.
        │
        ▼
2. Classify intent
   └─ Regex pattern matching → one of 6 query types.
      No LLM call here — fast, deterministic, auditable.
        │
        ▼
3. Draft reply via Claude
   └─ System prompt carries brand voice + property facts + 
      query-specific instructions. Claude only knows what I tell it.
        │
        ▼
4. Score + Route
   └─ auto_send / agent_review / escalate
```
 
The reason I liked this structure is that each step is independently testable. If the reply quality is bad, I look at step 3. If the routing is wrong, I look at step 4. I don't have to read 400 lines to find the problem.
 
---
 
## Confidence Scoring Logic
 
The score answers one question: *how much do I trust this reply?*
 
It's calculated in two parts — the base risk of the query type, then adjustments based on what the reply actually looks like.
 
### Base score by query type
 
| Query Type | Base Score | Why |
|---|---|---|
| `general_enquiry` | 0.90 | Factual, low stakes |
| `post_sales_checkin` | 0.88 | Guest already booked, just needs info |
| `pre_sales_availability` | 0.85 | Factual if context is current |
| `pre_sales_pricing` | 0.80 | Money involved — needs to be exact |
| `special_request` | 0.70 | AI can acknowledge, human needs to actually arrange it |
| `complaint` | 0.40 | Human must own this, always |
 
### Modifiers
 
| Signal | Change | Reason |
|---|---|---|
| Reply uses guest's first name | +0.05 | It's actually reading the context |
| Reply has a specific number or date | +0.05 | Concrete, not vague |
| Reply is under 30 words | −0.10 | Probably incomplete |
| Hedge phrases like "I think" or "I'm not sure" | −0.15 | Model is uncertain, flag it |
| "I cannot" or "I don't have" | −0.15 | Missing context, flag it |
 
### Routing
 
| Score | Action |
|---|---|
| ≥ 0.85 | `auto_send` |
| 0.60 – 0.84 | `agent_review` |
| < 0.60 | `escalate` |
 
Complaints are hard-capped at 0.55 no matter how good the reply looks. A 3am refund request should never go out without a human reading it first.
 
### Why not ask Claude to score its own confidence?
 
I thought about this. The problem is LLMs are not well-calibrated at self-assessment — Claude saying "I'm 90% confident" doesn't mean the reply is actually correct 90% of the time. My scoring is based on things I can actually observe in the reply — word count, presence of numbers, hedge phrases. Every deduction has a reason you can read and argue with. That felt more trustworthy for a guest-facing system.
 
---
 
## Query Classification
 
I used regex pattern matching instead of an LLM call for classification. The main reasons — it's fast (microseconds vs seconds), it's cheap (no extra API call), and if it gets something wrong I can read the rules and fix it immediately.
 
Rules run in priority order. Complaints go first because a message like *"the AC is broken and I want a refund"* contains both a complaint signal and a pricing signal — complaints should always win. General enquiry is the fallback if nothing matches.
 
The honest limitation: regex breaks on ambiguous messages. *"Is the pool available? Also the AC is not working."* would classify as a complaint and miss the availability question. The fix is multi-label classification — something I'd build next.
 
---
 
## Error Handling
 
| What breaks | Response |
|---|---|
| Invalid source channel | HTTP 422 — rejected before processing |
| Empty message | HTTP 422 |
| Claude API down | HTTP 503 |
| Rate limit hit | HTTP 429 |
| Anything unexpected | HTTP 500 + logged with message_id |
 
Each failure mode has its own status code so whatever is consuming this API knows exactly why it failed, not just that it did.
 
---
 
## What I'd Build Next
 
A few things I didn't get to but would want to:
 
**Property context from the database** — right now it's hardcoded in `context.py`. In production, `get_property(property_id)` would hit PostgreSQL instead of a dict. The rest of the code wouldn't change at all — that separation is already built in.
 
**Conversation history in the prompt** — right now Claude only sees the current message. If a guest asked about pricing an hour ago and now asks about availability, Claude doesn't know that. Passing the last few messages would make replies much more contextually aware.
 
**Webhook signature verification** — WhatsApp and Booking.com cryptographically sign their webhook payloads. Verifying this before processing is a production requirement I skipped for now.
 
**Embeddings-based classification** — regex works well for clear messages, but embedding labelled examples and using cosine similarity would handle edge cases and ambiguous phrasing much better.
 ## Test Results

All 5 tests passing as of submission.

| Test | Query Type | Confidence | Action | Result |
|---|---|---|---|---|
| Pre-sales availability + pricing (WhatsApp) | pre_sales_availability | 0.95 | auto_send | PASS |
| Complaint at 3am (WhatsApp) | complaint | 0.50 | escalate | PASS |
| Post-sales check-in info (Booking.com) | post_sales_checkin | 0.97 | auto_send | PASS |
| Special request (Instagram) | special_request | 0.75 | agent_review | PASS |
| Invalid source edge case | — | — | HTTP 422 | PASS |
## A Note on Testing

The API key provided in the assessment brief returned a credit balance error during testing. I tested the full pipeline using the Groq API (Llama 3.3 70B) as a temporary substitute to verify all 5 tests pass end to end, then switched back to the Anthropic client before submitting. 
The submitted code uses claude-sonnet-4-20250514 as specified. I have emailed ash.verma@nistula.life flagging the credits issue.





