SELECT d.id, d.doc_code, d.title, d.published_on, d.effective_on, d.card, a.only_if,
       (SELECT array_agg(s.old_doc_code ORDER BY s.old_doc_code)
        FROM supersessions s
        WHERE s.new_document_id = d.id AND s.review_status = 'approved') AS replaces,
       -- The place of the main rule in the PDF: the card says "(g)(1)", the paragraph is "(g)".
       (SELECT json_agg(json_build_object('page', c.page, 'bbox', c.bbox) ORDER BY c.chunk_index)
        FROM sections s JOIN chunks c ON c.section_id = s.id
        WHERE s.document_id = d.id AND c.pipeline = 'full' AND c.bbox IS NOT NULL
          AND s.section_ref = substring(d.card #>> '{actions,0,section_ref}' FROM '^\([a-z]\)')
       ) AS rule_boxes
FROM allowed_documents(%(model)s, %(prefix)s, %(number)s, %(role)s, %(as_of)s, true) a
JOIN documents d ON d.id = a.document_id
WHERE d.doc_type = 'directive'
ORDER BY a.only_if NULLS FIRST, d.effective_on DESC;
