"""Documents for the web and for the review: list, read, upload, approve and delete."""

import hashlib
from pathlib import Path

from psycopg import AsyncConnection
from psycopg.rows import dict_row

from app.ingest import BACKEND, AccessLevel, Result, ingest_file

UPLOADS = BACKEND / "uploads"

# The role check is inside the SQL, so private text never leaves the database. A technician also
# does not see a document that nobody has checked yet.
MAY_READ = """(%(role)s = 'manager'
               OR (d.access_level = 'technician' AND d.ingest_status = 'ready'))"""


async def _rows(conn: AsyncConnection, sql: str, params: dict) -> list[dict]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(sql, params)
        return await cur.fetchall()


async def load_documents(
    conn: AsyncConnection, role: str, codes: list[str] | None = None
) -> list[dict]:
    """Every document that this role may read, with its airplanes and links as short lines."""
    return await _rows(
        conn,
        f"""SELECT d.*,
                (SELECT array_agg(concat_ws(' ', coalesce(a.model, 'every model'),
                        CASE WHEN a.serial_from IS NULL THEN 'all serial numbers'
                             ELSE a.serial_prefix || a.serial_from || ' to '
                                  || a.serial_prefix || a.serial_to END,
                        '| only if: ' || a.only_if) ORDER BY a.id)
                 FROM document_applicability a WHERE a.document_id = d.id) AS airplanes,
                (SELECT array_agg(s.old_doc_code || ' (' || s.review_status || '): ' || s.summary)
                 FROM supersessions s WHERE s.new_document_id = d.id) AS links,
                (SELECT max(n.doc_code)
                 FROM supersessions s JOIN documents n ON n.id = s.new_document_id
                 WHERE s.old_doc_code = d.doc_code AND s.review_status = 'approved'
                   AND n.ingest_status = 'ready' AND n.effective_on <= current_date) AS replaced_by
            FROM documents d
            WHERE {MAY_READ} AND (%(codes)s::text[] IS NULL OR d.doc_code = ANY(%(codes)s))
            ORDER BY d.doc_code""",
        {"role": role, "codes": codes or None},
    )


async def document_file(conn: AsyncConnection, document_id: int, role: str) -> Path | None:
    rows = await _rows(
        conn,
        f"SELECT d.file_path FROM documents d WHERE d.id = %(id)s AND {MAY_READ}",
        {"id": document_id, "role": role},
    )
    return _existing(rows and rows[0]["file_path"])


async def figure_file(conn: AsyncConnection, figure_id: int, role: str) -> Path | None:
    rows = await _rows(
        conn,
        f"""SELECT f.image_path FROM figures f JOIN documents d ON d.id = f.document_id
            WHERE f.id = %(id)s AND {MAY_READ}""",
        {"id": figure_id, "role": role},
    )
    return _existing(rows and rows[0]["image_path"])


def _existing(saved: str | None) -> Path | None:
    path = BACKEND / saved if saved else None
    return path if path and path.is_file() else None


async def notice_changes(conn: AsyncConnection, code: str, role: str) -> dict | None:
    """The new notice and every notice that it replaced. id is None when the old notice is not
    loaded, so there is nothing to compare."""
    fields = "d.id, d.title, d.effective_on, d.card"
    new = await _rows(
        conn,
        f"SELECT d.doc_code, {fields} FROM documents d WHERE d.doc_code = %(code)s AND {MAY_READ}",
        {"code": code, "role": role},
    )
    if not new:
        return None
    old = await _rows(
        conn,
        f"""SELECT s.old_doc_code AS doc_code, s.summary, {fields}
            FROM supersessions s
            LEFT JOIN documents d ON d.doc_code = s.old_doc_code AND {MAY_READ}
            WHERE s.new_document_id = %(id)s AND s.review_status = 'approved'
            ORDER BY s.old_doc_code""",
        {"id": new[0]["id"], "role": role},
    )
    return {"new": new[0], "old": old}


async def add_document(
    conn: AsyncConnection, data: bytes, access_level: AccessLevel | None
) -> Result:
    """Save the file and read it with Gemini. After that it waits for a person."""
    UPLOADS.mkdir(exist_ok=True)
    # Our own name, because a name from outside could point to another folder.
    path = UPLOADS / f"{hashlib.sha256(data).hexdigest()}.pdf"
    is_new = not path.exists()
    keep = False
    try:
        path.write_bytes(data)
        result = await ingest_file(conn, path, access_level)
        keep = not result.skipped
        return result
    finally:
        if is_new and not keep:
            path.unlink(missing_ok=True)


async def decide_document(conn: AsyncConnection, document_id: int, correct: bool) -> str | None:
    """Returns the new status, or None when this document does not wait for a decision."""
    new = ("ready", None) if correct else ("failed", "rejected in the review")
    row = await (
        await conn.execute(
            """UPDATE documents SET ingest_status = %s, ingest_error = %s
               WHERE id = %s AND ingest_status = 'needs_review' RETURNING ingest_status""",
            (*new, document_id),
        )
    ).fetchone()
    return row and row[0]


async def delete_document(conn: AsyncConnection, document_id: int) -> bool:
    """Delete a document with its text, links and uploaded files. False: there is none."""
    params = {"id": document_id}
    async with conn.transaction():
        returns = await _rows(
            conn,
            """SELECT o.doc_code
               FROM supersessions s JOIN documents o ON o.doc_code = s.old_doc_code
               WHERE s.new_document_id = %(id)s AND s.review_status = 'approved'""",
            params,
        )
        if returns:  # its links go too, and then the old rule would count again
            old = " and ".join(row["doc_code"] for row in returns)
            raise ValueError(f"This notice replaced {old}. Delete {old} first.")
        files = await _rows(
            conn,
            """SELECT file_path AS path FROM documents WHERE id = %(id)s
               UNION ALL SELECT image_path FROM figures WHERE document_id = %(id)s""",
            params,
        )
        await conn.execute("DELETE FROM documents WHERE id = %(id)s", params)
    for row in files:
        path = (BACKEND / row["path"]).resolve()
        if path.is_relative_to(UPLOADS):  # never the sample files
            path.unlink(missing_ok=True)
    return bool(files)
