CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE documents (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    doc_code      TEXT NOT NULL UNIQUE,
    title         TEXT NOT NULL,
    doc_type      TEXT NOT NULL CHECK (doc_type IN ('manual','bulletin','parts_catalog','job_report','policy')),
    revision      TEXT,
    published_on  DATE NOT NULL,
    status        TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','withdrawn')),
    access_level  TEXT NOT NULL DEFAULT 'technician' CHECK (access_level IN ('technician','manager')),
    file_path     TEXT NOT NULL,
    sha256        TEXT NOT NULL,
    page_count    INT  NOT NULL,
    ingest_status TEXT NOT NULL DEFAULT 'pending'
                  CHECK (ingest_status IN ('pending','processing','needs_review','ready','failed')),
    ingest_error  TEXT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Which machines a document covers. NULL model = every model. NULL serial = open ended.
CREATE TABLE document_applicability (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id BIGINT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    model       TEXT,
    serial_from INT,
    serial_to   INT,
    CHECK (serial_from IS NULL OR serial_to IS NULL OR serial_from <= serial_to)
);
CREATE INDEX ON document_applicability (document_id);

-- Parent: a full section, sent to the LLM.
CREATE TABLE sections (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id BIGINT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    section_ref TEXT NOT NULL,
    heading     TEXT NOT NULL,
    content     TEXT NOT NULL,
    page_from   INT  NOT NULL,
    page_to     INT  NOT NULL,
    UNIQUE (document_id, section_ref)
);

-- Child: a small piece, used for searching.
CREATE TABLE chunks (
    id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id  BIGINT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    section_id   BIGINT REFERENCES sections(id) ON DELETE CASCADE,
    pipeline     TEXT NOT NULL CHECK (pipeline IN ('basic','full')),
    chunk_index  INT  NOT NULL,
    content      TEXT NOT NULL,
    context_line TEXT NOT NULL DEFAULT '',
    codes        TEXT[] NOT NULL DEFAULT '{}',
    page         INT  NOT NULL,
    bbox         REAL[],
    content_hash TEXT NOT NULL,
    embed_model  TEXT NOT NULL,
    embedding    VECTOR(768) NOT NULL,
    search_text  TSVECTOR GENERATED ALWAYS AS
                 (to_tsvector('english', context_line || ' ' || content)) STORED,
    UNIQUE (document_id, pipeline, chunk_index)
);
CREATE INDEX chunks_embedding_idx ON chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX chunks_search_idx    ON chunks USING gin (search_text);
CREATE INDEX chunks_codes_idx     ON chunks USING gin (codes);

-- "Bulletin X replaces section Y of document Z for these machines."
CREATE TABLE overrides (
    id                 BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_section_id  BIGINT NOT NULL REFERENCES sections(id) ON DELETE CASCADE,
    target_section_id  BIGINT NOT NULL REFERENCES sections(id) ON DELETE CASCADE,
    model              TEXT,
    serial_from        INT,
    serial_to          INT,
    summary            TEXT NOT NULL,
    review_status      TEXT NOT NULL DEFAULT 'suggested'
                       CHECK (review_status IN ('suggested','approved','rejected')),
    CHECK (source_section_id <> target_section_id)
);
CREATE INDEX ON overrides (target_section_id) WHERE review_status = 'approved';

CREATE TABLE query_runs (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    pipeline      TEXT NOT NULL,
    question      TEXT NOT NULL,
    model         TEXT,
    serial        INT,
    role          TEXT NOT NULL,
    outcome       TEXT NOT NULL CHECK (outcome IN ('answered','not_found','error')),
    answer        TEXT,
    citations     JSONB NOT NULL DEFAULT '[]',
    trace         JSONB NOT NULL DEFAULT '{}',
    input_tokens  INT NOT NULL DEFAULT 0,
    output_tokens INT NOT NULL DEFAULT 0,
    cost_usd      NUMERIC(10,6) NOT NULL DEFAULT 0,
    latency_ms    INT NOT NULL DEFAULT 0,
    feedback      SMALLINT CHECK (feedback IN (-1, 1)),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
