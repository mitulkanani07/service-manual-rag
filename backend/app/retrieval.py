"""Everything that asks the database which documents count. No AI decides anything here."""

import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from psycopg import AsyncConnection
from psycopg.rows import dict_row

from app.checks import DASHES, find_codes

SQL_DIR = Path(__file__).parent.parent / "db"
BASIC_SQL = (SQL_DIR / "basic_search.sql").read_text()
HYBRID_SQL = (SQL_DIR / "hybrid_search.sql").read_text()
MY_AIRPLANE_SQL = (SQL_DIR / "my_airplane.sql").read_text()
NEWEST_SQL = (SQL_DIR / "newest_notice.sql").read_text()


class WrongInput(ValueError):
    """A mistake that the user can correct. The text is safe to show to everyone."""


def split_serial(serial: str) -> tuple[str, int]:
    """'172S9491' -> ('172S', 9491) and '17281450' -> ('', 17281450)"""
    match = re.fullmatch(r"(.*?[A-Z])?(\d{1,9})", serial.strip().upper())
    if not match:
        raise WrongInput("This does not look like a serial number.")
    return match[1] or "", int(match[2])


@dataclass
class Airplane:
    model: str
    serial: str
    role: str = "technician"
    as_of: date = field(default_factory=date.today)

    def params(self) -> dict:
        prefix, number = split_serial(self.serial)
        return {
            "model": self.model,
            "prefix": prefix,
            "number": number,
            "role": self.role,
            "as_of": self.as_of,
        }


async def _rows(conn: AsyncConnection, sql: str, params: dict) -> list[dict]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(sql, params)
        return await cur.fetchall()


async def check_serial(conn: AsyncConnection, airplane: Airplane) -> None:
    """Stop when the serial number has the wrong form for the model. Without this check, a
    typing mistake would look like good news: 'no rules found'."""
    params = airplane.params()
    prefix = params["prefix"]
    # Very short numbers are single test airplanes. They count only when they match exactly.
    rows = await _rows(
        conn,
        """
        SELECT DISTINCT serial_prefix FROM document_applicability
        WHERE model = %(model)s
          AND (serial_prefix <> '' OR serial_from > 9999
               OR (serial_prefix = %(prefix)s
                   AND %(number)s BETWEEN serial_from AND serial_to))""",
        params,
    )
    known = {row["serial_prefix"] for row in rows}
    if known and prefix not in known:
        example = " or ".join(f"with {p}" if p else "without letters" for p in sorted(known))
        raise WrongInput(f"Serial numbers of the {airplane.model} are written {example}.")


async def typing_hint(conn: AsyncConnection, airplane: Airplane) -> str | None:
    """A mistyped number can have the right form, such as 99999999. Nobody can be sure, so this
    is a hint and not an error: a newer airplane may really have a higher number."""
    params = airplane.params()
    rows = await _rows(
        conn,
        """SELECT min(serial_from) FILTER (WHERE serial_prefix = %(prefix)s) AS low,
                  max(serial_to) FILTER (WHERE serial_prefix = %(prefix)s) AS high,
                  count(*) AS ranges
           FROM document_applicability WHERE model = %(model)s""",
        params,
    )
    low, high = rows[0]["low"], rows[0]["high"]
    if not rows[0]["ranges"]:
        return f"None of the notices names a {airplane.model}. Please check the model."
    if low is None or low <= params["number"] <= high:
        return None
    known = f"{params['prefix']}{low} to {params['prefix']}{high}"
    return (
        f"The notices name the {airplane.model} with the numbers {known}. Yours is not between "
        "them. Please check it on the data plate."
    )


async def check_model(conn: AsyncConnection, airplane: Airplane, question: str) -> None:
    """Stop when the question is about another airplane than the selected one: 'And for my
    172S?'. The rules of the wrong airplane would look like a normal answer."""
    codes = find_codes(question)
    if airplane.model in codes:
        return
    rows = await _rows(
        conn,
        "SELECT DISTINCT model FROM document_applicability WHERE model = ANY(%(codes)s)",
        {"codes": codes},
    )
    if rows:
        other = " and ".join(sorted(row["model"] for row in rows))
        raise WrongInput(
            f"You selected a {airplane.model}, but your question names a {other}. Please change "
            "the selected airplane, because its serial number is different too."
        )


async def allowed_documents(
    conn: AsyncConnection, airplane: Airplane, current_only: bool = True
) -> list[dict]:
    """The documents that this person may read and that name this airplane."""
    return await _rows(
        conn,
        """
        SELECT d.id, d.doc_code, a.only_if
        FROM allowed_documents(%(model)s, %(prefix)s, %(number)s, %(role)s, %(as_of)s,
                               %(current_only)s) a
        JOIN documents d ON d.id = a.document_id
        ORDER BY d.doc_code""",
        airplane.params() | {"current_only": current_only},
    )


async def basic_search(
    conn: AsyncConnection, embedding: list[float], top_k: int = 5, role: str | None = None
) -> list[dict]:
    """The chunks with the closest meaning. No filter for the airplane, and without a role also
    none for private documents."""
    return await _rows(conn, BASIC_SQL, {"embedding": str(embedding), "top_k": top_k, "role": role})


async def hybrid_search(
    conn: AsyncConnection,
    airplane: Airplane,
    *,
    question: str,
    embedding: list[float],
    codes: list[str],
    current_only: bool = True,
) -> list[dict]:
    """current_only=False is for the pipelines that do not know about replaced notices."""
    return await _rows(
        conn,
        HYBRID_SQL,
        {
            **airplane.params(),
            "question": question,
            "embedding": str(embedding),
            "codes": codes,
            "current_only": current_only,
        },
    )


async def full_texts(conn: AsyncConnection, chunk_ids: list[int]) -> dict[int, dict]:
    """The whole paragraph or picture around each chunk. A small piece is easy to find, but
    it often starts in the middle of a rule."""
    rows = await _rows(
        conn,
        """
        SELECT c.id, d.doc_code, d.title, d.published_on, d.effective_on,
               (SELECT array_agg(old_doc_code) FROM supersessions
                WHERE new_document_id = d.id AND review_status = 'approved') AS replaces,
               coalesce(s.heading, f.label, '') AS section,
               coalesce(s.content, f.ai_text, c.content) AS content,
               -- Gemini reads the whole paragraph, so the page must mark every piece of it.
               (SELECT json_agg(json_build_object('page', o.page, 'bbox', o.bbox)
                                ORDER BY o.chunk_index)
                FROM chunks o
                WHERE o.pipeline = 'full' AND o.bbox IS NOT NULL
                  AND (o.id = c.id OR o.section_id = c.section_id)) AS boxes
        FROM chunks c JOIN documents d ON d.id = c.document_id
        LEFT JOIN sections s ON s.id = c.section_id
        LEFT JOIN figures f ON f.id = c.figure_id
        WHERE c.id = ANY(%(ids)s)""",
        {"ids": chunk_ids},
    )
    return {row.pop("id"): row for row in rows}


async def my_airplane(conn: AsyncConnection, airplane: Airplane) -> list[dict]:
    """Every current rule for one airplane. only_if means: a person must check a part first."""
    return await _rows(conn, MY_AIRPLANE_SQL, airplane.params())


async def newest_notices(conn: AsyncConnection, codes: list[str], as_of: date) -> list[dict]:
    """[{asked: '2000-04-01', named: '2000-04-01', newest: '2013-11-11'}] for every asked number
    that is no longer the right one."""
    return await _rows(conn, NEWEST_SQL, {"codes": codes, "as_of": as_of})


def notice_fact(row: dict) -> str:
    """One sentence for the user. A printing mistake is not the same as a replaced notice."""
    if row["named"] == row["newest"]:
        return f"{row['asked']} is a wrong number that was printed for {row['newest']}."
    wrong = f", printed by mistake as {row['asked']}," if row["asked"] != row["named"] else ""
    return f"{row['named']}{wrong} was replaced by {row['newest']}."


def use_newest(text: str, newest: list[dict]) -> str:
    """Search for the valid notice, also when the question names an old one."""
    for row in newest:
        old = rf"(?<![\w-]){re.escape(row['asked'])}(?![\w-])"
        text = re.sub(old, row["newest"], text.translate(DASHES))
    return text
