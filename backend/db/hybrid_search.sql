WITH allowed AS (
    SELECT document_id AS id
    FROM allowed_documents(%(model)s, %(prefix)s, %(number)s, %(role)s, %(as_of)s, %(current_only)s)
),
semantic AS (
    SELECT id, row_number() OVER (ORDER BY distance, id) AS rank
    FROM (
        SELECT c.id, c.embedding <=> %(embedding)s::vector AS distance
        FROM chunks c
        WHERE c.pipeline = 'full' AND c.document_id IN (SELECT id FROM allowed)
        ORDER BY distance
        LIMIT 30
    ) s
),
q AS (
    -- Join the words with OR. The default joins them with AND, which finds nothing for long questions.
    SELECT to_tsquery('english', NULLIF(string_agg(quote_literal(lexeme), ' | '), '')) AS query
    FROM unnest(to_tsvector('english', %(question)s))
),
keyword AS (
    SELECT id, row_number() OVER (ORDER BY code_hit DESC, score DESC, id) AS rank
    FROM (
        SELECT c.id,
               c.codes && %(codes)s::text[]       AS code_hit,
               COALESCE(ts_rank_cd(c.search_text, q.query), 0) AS score
        FROM chunks c CROSS JOIN q
        WHERE c.pipeline = 'full'
          AND c.document_id IN (SELECT id FROM allowed)
          AND (c.search_text @@ q.query OR c.codes && %(codes)s::text[])
        ORDER BY code_hit DESC, score DESC
        LIMIT 30
    ) k
)
SELECT c.id, c.section_id, c.figure_id, c.document_id, c.content, c.page, c.bbox,
       s.rank AS semantic_rank, k.rank AS keyword_rank,
       COALESCE(1.0 / (60 + s.rank), 0) + COALESCE(1.0 / (60 + k.rank), 0) AS rrf_score
FROM semantic s
FULL OUTER JOIN keyword k USING (id)
JOIN chunks c ON c.id = COALESCE(s.id, k.id)
ORDER BY rrf_score DESC, c.id
LIMIT 20;
