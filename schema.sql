-- ============================================================
-- Nistula Unified Messaging Platform — PostgreSQL Schema
-- ============================================================
-- Author: Hridhima Srivastava
-- Assessment: Nistula Summer Technology Internship 2026
--
-- DESIGN PHILOSOPHY
-- ─────────────────
-- The schema is built around one core principle: a guest is a person,
-- not a channel identity. The same person may message via WhatsApp,
-- then Booking.com, then email. They should resolve to one guest record.
--
-- Three layers:
--   1. Identity layer   — guests, channel_identities
--   2. Reservation layer — reservations
--   3. Messaging layer  — conversations, messages, ai_message_metadata
-- ============================================================


-- ── Extensions ───────────────────────────────────────────────────────────────
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";  -- For uuid_generate_v4()
CREATE EXTENSION IF NOT EXISTS "pg_trgm";    -- For fuzzy name search later


-- ── 1. PROPERTIES ────────────────────────────────────────────────────────────
-- Master record for each villa / property.
CREATE TABLE properties (
    property_id     TEXT        PRIMARY KEY,                  -- e.g. 'villa-b1'
    name            TEXT        NOT NULL,
    location        TEXT        NOT NULL,
    max_guests      INTEGER     NOT NULL CHECK (max_guests > 0),
    bedrooms        INTEGER     NOT NULL CHECK (bedrooms > 0),
    base_rate_inr   NUMERIC(10,2) NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE properties IS
    'Master record for each Nistula villa. Referenced by reservations and messages.';


-- ── 2. GUESTS ─────────────────────────────────────────────────────────────────
-- One record per real person, regardless of how many channels they use.
-- Identity resolution (merging duplicates) is a background process.
CREATE TABLE guests (
    guest_id        UUID        PRIMARY KEY DEFAULT uuid_generate_v4(),
    full_name       TEXT        NOT NULL,
    email           TEXT        UNIQUE,                       -- nullable — may not be known
    phone           TEXT        UNIQUE,                       -- nullable — may not be known
    preferred_name  TEXT,                                     -- nickname / how they prefer to be addressed
    language        TEXT        NOT NULL DEFAULT 'en',
    notes           TEXT,                                     -- internal team notes about this guest
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_guests_email ON guests (email);
CREATE INDEX idx_guests_phone ON guests (phone);
CREATE INDEX idx_guests_name  ON guests USING gin (full_name gin_trgm_ops);

COMMENT ON TABLE guests IS
    'One record per real guest. A guest may have multiple channel identities '
    '(WhatsApp number, Booking.com profile, Airbnb handle) all pointing here.';


-- ── 3. CHANNEL IDENTITIES ────────────────────────────────────────────────────
-- Maps a platform-specific identity to a canonical guest record.
-- This is the identity resolution layer — one guest, many handles.
CREATE TABLE channel_identities (
    identity_id     UUID        PRIMARY KEY DEFAULT uuid_generate_v4(),
    guest_id        UUID        NOT NULL REFERENCES guests (guest_id) ON DELETE CASCADE,
    channel         TEXT        NOT NULL
                    CHECK (channel IN ('whatsapp','booking_com','airbnb','instagram','direct')),
    channel_user_id TEXT        NOT NULL,                     -- e.g. WhatsApp number, Airbnb user ID
    display_name    TEXT,                                     -- name as it appears on that platform
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (channel, channel_user_id)                         -- one identity per channel per guest
);

CREATE INDEX idx_channel_identities_guest ON channel_identities (guest_id);

COMMENT ON TABLE channel_identities IS
    'Maps platform-specific handles to canonical guest records. '
    'Allows one guest to message from WhatsApp and Booking.com and be recognised as the same person.';


-- ── 4. RESERVATIONS ──────────────────────────────────────────────────────────
CREATE TABLE reservations (
    reservation_id  UUID        PRIMARY KEY DEFAULT uuid_generate_v4(),
    booking_ref     TEXT        NOT NULL UNIQUE,              -- e.g. NIS-2024-0891
    guest_id        UUID        NOT NULL REFERENCES guests (guest_id),
    property_id     TEXT        NOT NULL REFERENCES properties (property_id),
    check_in_date   DATE        NOT NULL,
    check_out_date  DATE        NOT NULL,
    num_guests      INTEGER     NOT NULL CHECK (num_guests > 0),
    total_amount    NUMERIC(12,2),
    status          TEXT        NOT NULL DEFAULT 'confirmed'
                    CHECK (status IN ('enquiry','confirmed','checked_in','checked_out','cancelled')),
    source_channel  TEXT        CHECK (source_channel IN ('whatsapp','booking_com','airbnb','instagram','direct')),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT check_dates CHECK (check_out_date > check_in_date)
);

CREATE INDEX idx_reservations_guest    ON reservations (guest_id);
CREATE INDEX idx_reservations_property ON reservations (property_id);
CREATE INDEX idx_reservations_dates    ON reservations (check_in_date, check_out_date);

COMMENT ON TABLE reservations IS
    'One row per booking. Links a guest to a property for specific dates.';


-- ── 5. CONVERSATIONS ─────────────────────────────────────────────────────────
-- A conversation is a thread of messages on one channel for one guest.
-- A guest may have multiple conversations (pre-stay, during-stay, post-stay).
CREATE TABLE conversations (
    conversation_id UUID        PRIMARY KEY DEFAULT uuid_generate_v4(),
    guest_id        UUID        NOT NULL REFERENCES guests (guest_id),
    reservation_id  UUID        REFERENCES reservations (reservation_id),  -- nullable pre-booking
    property_id     TEXT        REFERENCES properties (property_id),
    channel         TEXT        NOT NULL
                    CHECK (channel IN ('whatsapp','booking_com','airbnb','instagram','direct')),
    status          TEXT        NOT NULL DEFAULT 'open'
                    CHECK (status IN ('open','resolved','escalated')),
    assigned_agent  TEXT,                                     -- agent username if escalated
    opened_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    resolved_at     TIMESTAMPTZ,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_conversations_guest        ON conversations (guest_id);
CREATE INDEX idx_conversations_reservation  ON conversations (reservation_id);
CREATE INDEX idx_conversations_status       ON conversations (status);

COMMENT ON TABLE conversations IS
    'A thread of messages between Nistula and one guest on one channel. '
    'May be pre-booking (no reservation_id) or post-booking.';


-- ── 6. MESSAGES ──────────────────────────────────────────────────────────────
-- Every inbound and outbound message across all channels.
CREATE TABLE messages (
    message_id          UUID        PRIMARY KEY DEFAULT uuid_generate_v4(),
    conversation_id     UUID        NOT NULL REFERENCES conversations (conversation_id),
    guest_id            UUID        NOT NULL REFERENCES guests (guest_id),
    direction           TEXT        NOT NULL CHECK (direction IN ('inbound', 'outbound')),
    channel             TEXT        NOT NULL
                        CHECK (channel IN ('whatsapp','booking_com','airbnb','instagram','direct')),
    message_text        TEXT        NOT NULL,
    raw_payload         JSONB,                                -- full original webhook payload
    query_type          TEXT                                  -- classification for inbound only
                        CHECK (query_type IN (
                            'pre_sales_availability','pre_sales_pricing',
                            'post_sales_checkin','special_request',
                            'complaint','general_enquiry'
                        )),
    sent_at             TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    delivered_at        TIMESTAMPTZ,                          -- confirmed delivery timestamp
    read_at             TIMESTAMPTZ                           -- read receipt if available
);

CREATE INDEX idx_messages_conversation ON messages (conversation_id);
CREATE INDEX idx_messages_guest        ON messages (guest_id);
CREATE INDEX idx_messages_query_type   ON messages (query_type);
CREATE INDEX idx_messages_sent_at      ON messages (sent_at DESC);

COMMENT ON TABLE messages IS
    'Every inbound and outbound message. Raw payload stored in JSONB for auditability. '
    'query_type populated for inbound messages by the classifier.';


-- ── 7. AI MESSAGE METADATA ────────────────────────────────────────────────────
-- HARDEST DESIGN DECISION — see explanation below.
-- Separate table for AI metadata rather than columns on messages.
CREATE TABLE ai_message_metadata (
    metadata_id         UUID        PRIMARY KEY DEFAULT uuid_generate_v4(),
    message_id          UUID        NOT NULL UNIQUE REFERENCES messages (message_id) ON DELETE CASCADE,
    -- Draft lifecycle
    ai_drafted          BOOLEAN     NOT NULL DEFAULT FALSE,
    ai_draft_text       TEXT,                                 -- original Claude draft before edits
    agent_edited        BOOLEAN     NOT NULL DEFAULT FALSE,
    agent_edit_text     TEXT,                                 -- what the agent changed it to
    -- Delivery decision
    send_action         TEXT        NOT NULL DEFAULT 'agent_review'
                        CHECK (send_action IN ('auto_send','agent_review','escalate')),
    auto_sent           BOOLEAN     NOT NULL DEFAULT FALSE,   -- TRUE if sent without human review
    -- Confidence
    confidence_score    NUMERIC(4,3) CHECK (confidence_score BETWEEN 0 AND 1),
    -- Timing
    drafted_at          TIMESTAMPTZ,
    reviewed_at         TIMESTAMPTZ,
    sent_at             TIMESTAMPTZ,
    -- Agent
    reviewed_by         TEXT                                  -- agent who reviewed / edited
);

CREATE INDEX idx_ai_metadata_message       ON ai_message_metadata (message_id);
CREATE INDEX idx_ai_metadata_confidence    ON ai_message_metadata (confidence_score);
CREATE INDEX idx_ai_metadata_send_action   ON ai_message_metadata (send_action);

COMMENT ON TABLE ai_message_metadata IS
    'AI draft lifecycle for outbound messages. Tracks whether a reply was AI drafted, '
    'agent edited, or auto-sent, along with confidence score and timing.';


-- ============================================================
-- HARDEST DESIGN DECISION
-- ============================================================
-- The toughest call was whether to put ai_drafted, confidence_score,
-- send_action, and agent_edit_text directly on the messages table
-- as nullable columns, or in a separate ai_message_metadata table.
--
-- I chose a separate table for three reasons:
--
-- 1. NOT every message has AI metadata. Inbound guest messages do not.
--    Outbound messages sent before AI was introduced do not. Nullable
--    columns on messages would spread NULLs everywhere and make the
--    schema misleading — a NULL confidence_score on a human-written
--    message from 2023 means something different from a NULL on a
--    failed AI draft today.
--
-- 2. The AI metadata has its own lifecycle (draft → review → edit → send).
--    Keeping it in a dedicated table makes it easy to query the AI
--    pipeline independently — e.g. "show all messages where agent
--    overrode the AI draft" — without touching the core message table.
--
-- 3. Future extensibility. If we later add multiple AI drafts per
--    message (e.g. A/B testing two prompts), one metadata row per
--    message becomes limiting. The current structure can evolve to
--    one-to-many without touching messages.
--
-- The tradeoff: a JOIN is required to get full message + AI context.
-- This is acceptable — it is a predictable JOIN on a UUID foreign key
-- with an index, not a performance problem.
-- ============================================================
