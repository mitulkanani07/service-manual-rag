-- The simple search: compares meaning only. It knows no airplanes, roles or replaced notices.
SELECT c.id, c.document_id, d.doc_code, d.effective_on, c.content, c.page, c.bbox,
       1 - (c.embedding <=> %(embedding)s::vector) AS similarity
FROM chunks c
JOIN documents d ON d.id = c.document_id
WHERE c.pipeline = 'basic' AND d.status = 'active' AND d.ingest_status = 'ready'
ORDER BY c.embedding <=> %(embedding)s::vector
LIMIT %(top_k)s;
