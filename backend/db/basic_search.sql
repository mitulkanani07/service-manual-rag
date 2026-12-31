-- The simple search: compares meaning only. It knows no airplanes or replaced notices.
-- role NULL: no check of the role either. Only the evaluation and the terminal do that.
SELECT c.id, c.document_id, d.doc_code, d.effective_on, c.content, c.page, c.bbox,
       1 - (c.embedding <=> %(embedding)s::vector) AS similarity
FROM chunks c
JOIN documents d ON d.id = c.document_id
WHERE c.pipeline = 'basic' AND d.status = 'active' AND d.ingest_status = 'ready'
  AND (%(role)s::text IS NULL OR d.access_level = 'technician' OR %(role)s = 'manager')
ORDER BY c.embedding <=> %(embedding)s::vector
LIMIT %(top_k)s;
