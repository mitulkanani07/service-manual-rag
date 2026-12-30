SELECT d.id, d.doc_code, d.title, d.published_on, d.effective_on, d.card, a.only_if,
       (SELECT array_agg(s.old_doc_code ORDER BY s.old_doc_code)
        FROM supersessions s
        WHERE s.new_document_id = d.id AND s.review_status = 'approved') AS replaces
FROM allowed_documents(%(model)s, %(prefix)s, %(number)s, %(role)s, %(as_of)s, true) a
JOIN documents d ON d.id = a.document_id
WHERE d.doc_type = 'directive'
ORDER BY a.only_if NULLS FIRST, d.effective_on DESC;
