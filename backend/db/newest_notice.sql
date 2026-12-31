-- "What does 2000-04-01 say?" -> 2013-11-11, because that notice replaced it.
WITH RECURSIVE chain (asked, code, path) AS (
    SELECT c.asked, COALESCE(d.doc_code, c.asked), ARRAY[COALESCE(d.doc_code, c.asked)]
    FROM unnest(%(codes)s::text[]) AS c (asked)
    LEFT JOIN documents d ON c.asked = ANY(d.other_codes)
    UNION ALL
    SELECT chain.asked, n.doc_code, chain.path || n.doc_code
    FROM chain
    -- People leave out the revision: "87-20-03" also means "87-20-03 R2".
    JOIN supersessions s ON chain.code IN (s.old_doc_code, split_part(s.old_doc_code, ' ', 1))
                        AND s.review_status = 'approved'
    JOIN documents n ON n.id = s.new_document_id
    WHERE n.ingest_status = 'ready'
      AND n.effective_on <= %(as_of)s
      AND n.doc_code <> ALL (chain.path)
)
-- named: the notice with this number. It differs from asked when a wrong number was printed.
SELECT DISTINCT ON (asked) asked, path[1] AS named, code AS newest
FROM chain
WHERE code <> asked
ORDER BY asked, cardinality(path) DESC;
