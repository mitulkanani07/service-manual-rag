CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE documents (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    doc_code      TEXT NOT NULL UNIQUE,              -- 2013-11-11 or SHOP-JOBS
    other_codes   TEXT[] NOT NULL DEFAULT '{}',      -- wrong numbers that were printed by mistake
    title         TEXT NOT NULL,
    doc_type      TEXT NOT NULL CHECK (doc_type IN ('directive','shop_note','policy')),
    published_on  DATE NOT NULL,
    effective_on  DATE NOT NULL,                     -- the rule counts from this day
    card          JSONB,                             -- short version: danger, action, deadline, parts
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

-- Which airplanes a document covers. NULL model = every model. NULL serial_from = every serial.
-- '172S9491' is stored as prefix '172S' and number 9491. '17281450' has an empty prefix.
CREATE TABLE document_applicability (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id   BIGINT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    model         TEXT,
    serial_prefix TEXT NOT NULL DEFAULT '',
    serial_from   INT,
    serial_to     INT,
    only_if       TEXT,                              -- 'A KAP 140 autopilot is installed'
    CHECK ((serial_from IS NULL) = (serial_to IS NULL)),
    CHECK (serial_from <= serial_to)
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

-- A drawing, or a table that was saved as a picture.
CREATE TABLE figures (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id BIGINT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    kind        TEXT NOT NULL CHECK (kind IN ('drawing','table')),
    label       TEXT NOT NULL,                       -- 'Figure 5. Seat rail'
    page        INT  NOT NULL,
    bbox        REAL[] NOT NULL,
    image_path  TEXT NOT NULL,
    ai_text     TEXT NOT NULL                        -- written by Gemini, helps the search
);

-- Child: a small piece, used for searching.
CREATE TABLE chunks (
    id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id  BIGINT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    section_id   BIGINT REFERENCES sections(id) ON DELETE CASCADE,
    figure_id    BIGINT REFERENCES figures(id) ON DELETE CASCADE,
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

-- "The new notice replaces the old notice." The old number is text, because the old notice
-- may not be loaded. If someone loads it later, the link already works.
CREATE TABLE supersessions (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    new_document_id BIGINT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    old_doc_code    TEXT   NOT NULL,
    summary         TEXT   NOT NULL,                 -- one sentence about what changed
    review_status   TEXT   NOT NULL DEFAULT 'suggested'
                    CHECK (review_status IN ('suggested','approved','rejected')),
    UNIQUE (new_document_id, old_doc_code)
);
CREATE INDEX ON supersessions (old_doc_code) WHERE review_status = 'approved';

CREATE TABLE query_runs (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    pipeline      TEXT NOT NULL,
    question      TEXT NOT NULL,
    model         TEXT,
    serial        TEXT,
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

-- The one place that decides which documents count for an airplane. Search and the
-- "My airplane" page both use it, so they can never disagree.
CREATE FUNCTION allowed_documents(
    p_model TEXT, p_prefix TEXT, p_number INT, p_role TEXT, p_as_of DATE, p_current_only BOOLEAN
) RETURNS TABLE (document_id BIGINT, only_if TEXT)
LANGUAGE sql STABLE AS $$
    SELECT DISTINCT ON (d.id) d.id, a.only_if
    FROM documents d
    JOIN document_applicability a ON a.document_id = d.id
    WHERE d.status = 'active'
      AND d.ingest_status = 'ready'
      AND d.effective_on <= p_as_of
      AND (d.access_level = 'technician' OR p_role = 'manager')
      AND (a.model IS NULL OR a.model = p_model)
      AND (a.serial_from IS NULL
           OR (a.serial_prefix = p_prefix AND p_number BETWEEN a.serial_from AND a.serial_to))
      AND NOT (p_current_only AND EXISTS (
          SELECT 1
          FROM supersessions s
          JOIN documents n ON n.id = s.new_document_id
          WHERE s.old_doc_code = d.doc_code
            AND s.review_status = 'approved'
            AND n.ingest_status = 'ready'
            AND n.effective_on <= p_as_of
      ))
    ORDER BY d.id, a.only_if NULLS FIRST
$$;
