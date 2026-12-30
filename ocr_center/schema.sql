-- Idempotent schema. Applied on startup.
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE IF NOT EXISTS documents (
    id              uuid PRIMARY KEY,
    tenant_id       text        NOT NULL,
    filename        text        NOT NULL,
    mime_type       text        NOT NULL,
    size_bytes      bigint      NOT NULL,
    sha256          char(64)    NOT NULL,
    storage_key     text        NOT NULL,
    language        text        NOT NULL,
    status          text        NOT NULL DEFAULT 'uploaded'
                    CHECK (status IN ('uploaded', 'processing', 'completed', 'failed')),
    engine          text,
    engine_version  text,
    page_count      integer,
    attempts        integer     NOT NULL DEFAULT 0,
    error           text,
    warnings        jsonb       NOT NULL DEFAULT '[]'::jsonb,
    created_at      timestamptz NOT NULL DEFAULT now(),
    started_at      timestamptz,
    completed_at    timestamptz
);
CREATE INDEX IF NOT EXISTS documents_tenant_created ON documents (tenant_id, created_at DESC);
CREATE INDEX IF NOT EXISTS documents_queue ON documents (created_at) WHERE status = 'uploaded';
CREATE INDEX IF NOT EXISTS documents_tenant_sha ON documents (tenant_id, sha256);

CREATE TABLE IF NOT EXISTS results (
    document_id     uuid PRIMARY KEY REFERENCES documents (id) ON DELETE CASCADE,
    text            text        NOT NULL,
    markdown        text        NOT NULL,
    result          jsonb       NOT NULL,
    -- lower-cased text with all whitespace removed: Thai has no word spacing and
    -- OCR inserts spaces inconsistently, so substring search runs on this.
    search_text     text        NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS results_search_trgm ON results USING gin (search_text gin_trgm_ops);

ALTER TABLE documents ADD COLUMN IF NOT EXISTS quality text;
-- Human corrections live apart from the machine output in `results`, which is never edited.
CREATE TABLE IF NOT EXISTS corrections (
    document_id  uuid        NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    page         integer     NOT NULL,
    text         text        NOT NULL,
    status       text        NOT NULL DEFAULT 'HUMAN_VERIFIED'
                 CHECK (status IN ('HUMAN_VERIFIED', 'NEEDS_SOURCE_VERIFICATION')),
    search_text  text        NOT NULL,
    updated_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (document_id, page)
);

-- Append-only log of every correction: `corrections` holds the current text, this holds how it got there.
CREATE TABLE IF NOT EXISTS correction_events (
    id            bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id   uuid        NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    page          integer     NOT NULL,
    action        text        NOT NULL CHECK (action IN ('saved', 'removed')),
    text          text,
    status        text,
    machine_text  text,       -- the OCR text of the page at that moment; reprocessing replaces `results`
    created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS correction_events_document ON correction_events (document_id, id);

-- OCR results that a later reading replaced. `results` holds the current one.
CREATE TABLE IF NOT EXISTS result_history (
    id           bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id  uuid        NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    result       jsonb       NOT NULL,
    created_at   timestamptz NOT NULL,
    replaced_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS result_history_document ON result_history (document_id, id);
