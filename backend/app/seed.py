"""The loaded documents as files, so another person can start without an API key.

Each table is one compressed CSV file in seed/. PostgreSQL writes and reads them itself, so every
number of every vector stays exactly the same. The ids stay the same too, because the saved
answers of the demo mode point to them.
"""

import csv
import gzip
import io
import shutil
from typing import Literal

from psycopg import AsyncConnection, sql

from app.ingest import BACKEND, FIGURE_DIR

SEED = BACKEND / "seed"
SAMPLES = "sample/pdfs/"
# Parents first, because the other tables point to them.
TABLES = (
    "documents",
    "document_applicability",
    "sections",
    "figures",
    "chunks",
    "supersessions",
)


async def export_seed(conn: AsyncConnection) -> dict[str, int]:
    """Write every table to seed/. Returns the number of rows of each table."""
    rows = await _all(
        conn,
        """SELECT doc_code FROM documents
           WHERE ingest_status <> 'ready' OR NOT starts_with(file_path, %s) ORDER BY doc_code""",
        (SAMPLES,),
    )
    if rows:  # the seed is public, and its PDF would be missing for everybody else
        codes = ", ".join(code for (code,) in rows)
        raise ValueError(f"Only checked documents from {SAMPLES} can be exported, not: {codes}")

    SEED.mkdir(exist_ok=True)
    counts = {}
    for table in TABLES:
        columns = await _all(
            conn,
            """SELECT column_name FROM information_schema.columns
               WHERE table_schema = 'public' AND table_name = %s AND is_generated = 'NEVER'
               ORDER BY ordinal_position""",
            (table,),
        )
        query = sql.SQL(
            "COPY (SELECT {} FROM {} ORDER BY id) TO STDOUT (FORMAT csv, HEADER)"
        ).format(_names([name for (name,) in columns]), sql.Identifier(table))
        async with conn.cursor() as cur:
            async with cur.copy(query) as copy:
                data = b"".join([bytes(block) async for block in copy])
            counts[table] = cur.rowcount
        # mtime=0: the same data always gives the same file, so Git shows only real changes.
        _file(table).write_bytes(gzip.compress(data, mtime=0))

    pictures = SEED / "figures"
    shutil.rmtree(pictures, ignore_errors=True)
    pictures.mkdir()
    for (path,) in await _all(conn, "SELECT image_path FROM figures ORDER BY id"):
        shutil.copyfile(BACKEND / path, pictures / (BACKEND / path).name)
    return counts


async def load_seed(conn: AsyncConnection) -> dict[str, int]:
    """Fill an empty database. All or nothing: a problem leaves the database as it was."""
    counts = {}
    async with conn.transaction():
        for table in TABLES:
            data = gzip.decompress(_file(table).read_bytes())
            header = data.split(b"\n", 1)[0].decode().split(",")
            name = sql.Identifier(table)
            async with conn.cursor() as cur:
                query = sql.SQL("COPY {} ({}) FROM STDIN (FORMAT csv, HEADER)")
                async with cur.copy(query.format(name, _names(header))) as copy:
                    await copy.write(data)
                counts[table] = cur.rowcount
            # The next document that somebody adds must not get an id that is already taken.
            await conn.execute(
                sql.SQL(
                    """SELECT setval(pg_get_serial_sequence({}, 'id'), max(id)) FROM {}
                       HAVING max(id) IS NOT NULL"""
                ).format(sql.Literal(table), name)
            )
        FIGURE_DIR.mkdir(parents=True, exist_ok=True)
        for picture in (SEED / "figures").glob("*.png"):
            shutil.copyfile(picture, FIGURE_DIR / picture.name)
    return counts


async def compare_with_seed(conn: AsyncConnection) -> Literal["empty", "same", "other"]:
    """Are the documents in the database the ones from seed/?"""
    loaded = await _all(conn, "SELECT id, doc_code, sha256 FROM documents ORDER BY id")
    if not loaded:
        return "empty"
    saved = [(int(d["id"]), d["doc_code"], d["sha256"]) for d in read_table("documents")]
    return "same" if loaded == saved else "other"


def read_table(table: str) -> list[dict[str, str]]:
    text = gzip.decompress(_file(table).read_bytes()).decode()
    return list(csv.DictReader(io.StringIO(text, newline="")))


def _file(table: str):
    return SEED / f"{table}.csv.gz"


def _names(columns: list[str]) -> sql.Composed:
    return sql.SQL(", ").join(map(sql.Identifier, columns))


async def _all(conn: AsyncConnection, query: str, params: tuple = ()) -> list[tuple]:
    return await (await conn.execute(query, params)).fetchall()
