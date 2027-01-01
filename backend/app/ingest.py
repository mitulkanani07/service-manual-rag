"""PDF -> database. Gemini reads and writes, code checks, and a person confirms at the end."""

import asyncio
import hashlib
import io
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Literal

import pypdfium2 as pdfium
from psycopg import AsyncConnection
from pydantic import BaseModel, Field, field_validator

from app.checks import check_answer, find_codes
from app.config import settings
from app.gemini import Usage, as_document, embed, generate_json
from app.parse import Box, Picture, Section, chunk_section, join_lines, parse_pdf
from app.prompts import READ_DETAILS, READ_PICTURE, WRITE_CARD, WRITE_SHORT, as_data
from app.retrieval import WrongInput, split_serial

BACKEND = Path(__file__).parent.parent
FIGURE_DIR = BACKEND / "uploads" / "figures"
MAX_BYTES = 20 * 1024 * 1024
MAX_PAGES = 200
NOTICE_NUMBER = re.compile(r"\d{4}-\d{2}-\d{2}")
PAGE_HEADER = re.compile(r"Federal Register\s*/\s*Vol[^\n\r]*\d{4}")
AFFECTED = re.compile(r"applicability|airplanes are affected", re.IGNORECASE)
SERIAL = re.compile(r"(?<![\w-])[A-Z]{0,2}(?:\d{3}[A-Z]{1,2}\d{4,5}|\d{7,8})(?![\w-])")

AccessLevel = Literal["technician", "manager"]


# ---------- What Gemini must return ----------


class PictureText(BaseModel):
    kind: Literal["drawing", "table"]
    labels: list[str] = Field(description="Titles as printed, such as 'Figure 5. Seat rail'")
    text: str = Field(
        description="Table: the exact content as Markdown. Drawing: every printed "
        "word and number, then one or two sentences about what it shows."
    )
    unreadable_parts: list[str] = Field(description="Places you could not read clearly")


class Applies(BaseModel):
    model: str | None = Field(
        description="Model such as 172R. Null only if all models are covered."
    )
    serials: list[str] = Field(
        description="As printed: '17281188-17281390' or '17281130'. "
        "Empty if all serial numbers are covered."
    )
    only_if: str | None = Field(description="A part or change that must be installed, if any")

    @field_validator("model")
    @classmethod
    def only_the_name(cls, value: str | None) -> str | None:
        """'Model 172F (USAF T-41A)' -> '172F'. The name must match what a person selects."""
        return re.sub(r"^Models? |\s*\(.*", "", value.strip()) if value else None


class Replaces(BaseModel):
    old_code: str = Field(description="Number of the notice that is superseded")
    summary: str = Field(description="One sentence about what changed")


class DocumentDetails(BaseModel):
    doc_code: str = Field(description="Number in the header, in the form 2013-11-11")
    title: str
    doc_type: Literal["directive", "shop_note", "policy"]
    published_on: date
    effective_on: date
    applies_to: list[Applies]
    replaces: list[Replaces] = Field(description="Only notices that this one supersedes")


class CardAction(BaseModel):
    do: str = Field(description="What to do, in simple words, at most 40 words")
    deadline: str = Field(description="When, with the exact numbers from the text")
    parts: list[str]
    section_ref: str = Field(description="Paragraph of the rule, such as (g)")


class Card(BaseModel):
    danger: str = Field(description="What can go wrong, one simple sentence")
    actions: list[CardAction]


class Short(BaseModel):
    """What the owner sees first. The complete card is one click away."""

    name: str
    todo: str
    how_often: str
    why: str
    place: Literal[
        "oil pressure switch",
        "fuel servo or mixture control",
        "autopilot",
        "circuit breakers",
        "fuel pipe",
        "fuel hoses in the engine space",
        "wing strut or door post",
        "seat rails",
        "map light switch",
        "other",
    ]


# ---------- What we save ----------


@dataclass
class Figure:
    picture: Picture
    read: PictureText
    image_path: str

    @property
    def label(self) -> str:
        return "; ".join(self.read.labels) or f"Picture on page {self.picture.page}"


@dataclass
class ChunkRow:
    pipeline: str
    content: str
    page: int
    context_line: str = ""
    bbox: Box | None = None
    section_ref: str | None = None
    figure: int | None = None  # position in the list of figures

    @property
    def embed_text(self) -> str:
        return as_document(self.context_line or "none", self.content)

    @property
    def content_hash(self) -> str:
        return hashlib.sha256(self.embed_text.encode()).hexdigest()


@dataclass
class Result:
    doc_code: str
    skipped: bool = False
    problems: list[str] = field(default_factory=list)
    usages: list[Usage] = field(default_factory=list)
    chunks: int = 0
    embedded: int = 0


# ---------- Steps without AI ----------


def read_pages(path: Path) -> list[str]:
    """Check the file, then return the plain text of each page, exactly as a simple app sees it."""
    if path.stat().st_size > MAX_BYTES or not path.read_bytes().startswith(b"%PDF"):
        raise WrongInput("The file is not a PDF or is larger than 20 MB")
    try:
        opened = pdfium.PdfDocument(path)
    except pdfium.PdfiumError:
        raise WrongInput("The PDF is damaged or has a password") from None
    with opened as pdf:
        if len(pdf) > MAX_PAGES:
            raise WrongInput(f"The PDF has more than {MAX_PAGES} pages")
        return [re.sub(r"[\x00\x02\ufffe]", "", p.get_textpage().get_text_bounded()) for p in pdf]


def cut_picture(path: Path, picture: Picture) -> bytes:
    """Save one picture as a PNG with 200 dots per inch and return its bytes."""
    scale = 200 / 72  # PDF positions use 72 points per inch
    with pdfium.PdfDocument(path) as pdf:
        page = pdf[picture.page - 1].render(scale=scale).to_pil()
    buffer = io.BytesIO()
    page.crop(tuple(int(v * scale) for v in picture.bbox)).save(buffer, "PNG")
    return buffer.getvalue()


def section_text(section: Section) -> str:
    """Full text of a section. Normal lines are joined, each table row stays on its own line."""
    parts: list[str] = []
    lines: list[str] = []
    for block in [*section.blocks, None]:
        if block and not block.is_table:
            lines.append(block.text)
            continue
        if lines:
            parts.append(join_lines(lines))
            lines = []
        if block:
            parts.append(block.text)
    return "\n".join(parts)


def basic_chunks(pages: list[str], size: int = 1000, overlap: int = 200) -> list[ChunkRow]:
    """The simple way: join all pages and cut by size, without looking at the content."""
    text, starts = "", []
    for page in pages:
        starts.append(len(text))
        text += re.sub(r"\s+", " ", page).strip() + " "
    chunks = []
    for start in range(0, max(len(text) - overlap, 1), size - overlap):
        page = sum(s <= start for s in starts)
        if content := text[start : start + size].strip():
            chunks.append(ChunkRow("basic", content, page))
    return chunks


def full_chunks(
    code: str, title: str, sections: list[Section], figures: list[Figure]
) -> list[ChunkRow]:
    """One chunk stays inside one paragraph. The context line says where the text belongs."""
    chunks = []
    for section in sections:
        ref = section.ref if section.ref.startswith("(") else ""
        heading = section.heading
        if ref and not heading.startswith(ref):
            heading = f"{ref} {heading}"
        context = f"{code} {title} > {heading}"
        chunks += [
            ChunkRow("full", c.text, c.page, context, c.bbox, section_ref=section.ref)
            for c in chunk_section(section)
        ]
    for number, figure in enumerate(figures):
        context = f"{code} {title} > {figure.label}"
        chunks.append(
            ChunkRow(
                "full",
                figure.read.text,
                figure.picture.page,
                context,
                figure.picture.bbox,
                figure=number,
            )
        )
    return chunks


def split_range(printed: str) -> tuple[str, int, int, bool]:
    """'172S8001-172S8324' -> ('172S', 8001, 8324, True). The last value is False when the
    letters at the start and the end are different, so a person must look at it."""
    first, _, last = printed.replace(" ", "").partition("-")
    prefix, low = split_serial(first)
    last_prefix, high = split_serial(last or first)
    return prefix, low, high, prefix == last_prefix


def split_ok(printed: str) -> bool:
    try:
        return bool(split_range(printed))
    except ValueError:
        return False


def document_text(pages: list[str], sections: list[Section], figures: list[Figure]) -> str:
    """Everything Gemini needs to fill in the form."""
    # The parser removes the page headers, but the publishing day is printed only there.
    # The first page of an issue has another header, so look at all pages.
    header = PAGE_HEADER.search("\n".join(pages))
    parts = [f"Published in: {header[0].strip()}"] if header else []
    parts += [f"[{s.ref}] {s.heading}\n{section_text(s)}" for s in sections]
    parts += [f"[Picture on page {f.picture.page}] {f.label}\n{f.read.text}" for f in figures]
    return "\n\n".join(parts)


def rule_text(sections: list[Section], figures: list[Figure]) -> str:
    """The rule itself with its pictures, without the background text before it."""
    start = next((n for n, s in enumerate(sections) if s.ref == "rule"), 0)
    parts = [f"[{s.ref}] {s.heading}\n{section_text(s)}" for s in sections[start:]]
    parts += [f"{f.label}\n{f.read.text}" for f in figures]
    return "\n\n".join(parts)


def affected_text(sections: list[Section]) -> str:
    """The paragraph of the rule that lists the airplanes."""
    return "\n".join(
        section_text(s) for s in sections if s.ref.startswith("(") and AFFECTED.search(s.heading)
    )


def check_details(details: DocumentDetails, text: str, affected: str = "") -> list[str]:
    """Compare the form from Gemini with the text of the document. No AI is used here.

    affected: the paragraph that lists the airplanes. Every serial number in it must be used.
    """
    problems = []
    used = {p for a in details.applies_to for s in a.serials for p in s.replace(" ", "").split("-")}
    if missing := sorted(set(SERIAL.findall(affected)) - used - {f"FR{u}" for u in used}):
        problems.append(f"serial numbers are in the document but not used: {', '.join(missing)}")
    if details.doc_type == "directive" and any(a.model is None for a in details.applies_to):
        problems.append("saved for every model: is that right?")
    whole = [a.model for a in details.applies_to if a.model and not a.serials]
    if whole and used:
        problems.append(f"saved with all serial numbers, is that right? {', '.join(whole)}")
    for applies in details.applies_to:
        name = applies.model or "all models"
        if applies.model and applies.model not in text:
            problems.append(f"model {applies.model} is not in the document")
        for printed in applies.serials:
            problems += [
                f"{name}: serial number {part} is not in the document"
                for part in printed.replace(" ", "").split("-")
                if part not in text
            ]
            try:
                _, low, high, same_letters = split_range(printed)
            except ValueError:
                problems.append(f"{name}: '{printed}' is not a serial number")
                continue
            if not same_letters:
                problems.append(f"{name}: {printed} has different letters at the start and the end")
            if low > high:
                problems.append(f"{name}: {printed} ends before it starts")
        # 172S numbers start with 172S. A number without letters there belongs to another model.
        starts = {
            re.match(r"(.*?[A-Z])?(?=\d+$)", p.split("-")[0])[0]
            for p in applies.serials
            if re.search(r"\d{4}", p) and split_ok(p)
        }
        if len(starts) > 1:
            problems.append(f"{name}: two kinds of serial numbers, maybe from another model")
    if not details.applies_to:
        problems.append("no airplanes were found")
    for code in [details.doc_code, *(r.old_code for r in details.replaces)]:
        if code not in text:
            problems.append(f"notice number {code} is not in the document")
    for name, day in [("published", details.published_on), ("start", details.effective_on)]:
        printed = [f"{day:%B} {day.day}, {day.year}", f"{day.day} {day:%B} {day.year}"]
        if not any(p in text for p in printed):
            problems.append(f"{name} date {day} is not in the document")
    return problems


def other_numbers(doc_code: str, sections: list[Section]) -> list[str]:
    """A wrong number that is printed at the start of the rule. Notice 2001-06-17 has one."""
    rule = next((s.heading for s in sections if s.ref == "rule"), "")
    return [n for n in NOTICE_NUMBER.findall(rule) if n != doc_code]


# ---------- Steps with Gemini ----------


async def read_pictures(path: Path, pictures: list[Picture]) -> tuple[list[Figure], list[Usage]]:
    async def read(number: int, picture: Picture) -> tuple[Figure, Usage]:
        png = cut_picture(path, picture)
        result, usage = await generate_json(
            settings.fast_model, READ_PICTURE, "Copy this picture.", PictureText, image_png=png
        )
        FIGURE_DIR.mkdir(parents=True, exist_ok=True)
        file = FIGURE_DIR / f"{path.stem}-{number}.png"
        file.write_bytes(png)
        return Figure(picture, result, str(file.relative_to(BACKEND))), usage

    done = await asyncio.gather(*(read(n, p) for n, p in enumerate(pictures, start=1)))
    return [figure for figure, _ in done], [usage for _, usage in done]


async def write_card(title: str, rule: str) -> tuple[Card, list[str], list[Usage]]:
    """Write the card and check its numbers. One second try, then a person must decide."""
    prompt, usages, problems = f"Topic: {title}\n\n<rule>\n{as_data(rule)}\n</rule>", [], []
    for _ in range(2):
        hint = f"\n\nYour last card had mistakes: {'; '.join(problems)}." if problems else ""
        card, usage = await generate_json(settings.answer_model, WRITE_CARD, prompt + hint, Card)
        usages.append(usage)
        words = [card.danger]
        for action in card.actions:
            words += [action.do, action.deadline, *action.parts]
        problems = check_answer(" ".join(words) + " [S1]", {1: rule}, known_text=title)
        if not card.actions:
            problems.append("the card has no actions")
        if not problems:
            break
    return card, [f"card: {p}" for p in problems], usages


async def write_short(title: str, card: dict) -> tuple[Short, list[str], list[Usage]]:
    """Like write_card, but written from the card. So its numbers were checked two times."""
    text = json.dumps({"danger": card["danger"], "actions": card["actions"]}, ensure_ascii=False)
    prompt, usages, problems = f"Topic: {title}\n\n<card>\n{as_data(text)}\n</card>", [], []
    for _ in range(2):
        hint = f"\n\nYour last text had mistakes: {'; '.join(problems)}." if problems else ""
        short, usage = await generate_json(settings.answer_model, WRITE_SHORT, prompt + hint, Short)
        usages.append(usage)
        words = " ".join([short.name, short.todo, short.how_often, short.why])
        problems = check_answer(f"{words} [S1]", {1: text}, known_text=title)
        if not problems:
            break
    return short, [f"short text: {p}" for p in problems], usages


# ---------- The whole flow ----------


async def ingest_file(
    conn: AsyncConnection,
    path: Path,
    access_level: AccessLevel | None = None,
    force: bool = False,
    log: Callable[[str], None] = lambda _: None,
) -> Result:
    """Read one PDF and save it. All Gemini calls happen first, then one short transaction."""
    pages = read_pages(path)
    sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
    row = await (
        await conn.execute("SELECT doc_code FROM documents WHERE sha256 = %s", (sha256,))
    ).fetchone()
    if row and not force:
        return Result(row[0], skipped=True)

    sections, pictures = parse_pdf(str(path))
    log(f"{len(sections)} sections, {len(pictures)} pictures")
    figures, usages = await read_pictures(path, pictures)

    text = document_text(pages, sections, figures)
    # The larger model reads the form and writes the card. The small model mixed up two
    # airplanes in the table of notice 2006-17-04, and that would hide a safety rule.
    details, usage = await generate_json(
        settings.answer_model,
        READ_DETAILS,
        f"<document>\n{as_data(text)}\n</document>",
        DocumentDetails,
    )
    usages.append(usage)
    problems = check_details(details, text, affected_text(sections))
    problems += [
        f"{f.label}: could not read {part}" for f in figures for part in f.read.unreadable_parts
    ]
    others = other_numbers(details.doc_code, sections)
    problems += [f"the rule prints another number: {n}" for n in others]
    log(f"{len(details.applies_to)} models, replaces {[r.old_code for r in details.replaces]}")

    card = None
    if details.doc_type == "directive":
        rule = rule_text(sections, figures)
        written, card_problems, card_usages = await write_card(details.title, rule)
        card = written.model_dump()
        short, short_problems, short_usages = await write_short(details.title, card)
        card["short"] = short.model_dump()
        problems += card_problems + short_problems
        usages += card_usages + short_usages

    chunks = full_chunks(details.doc_code, details.title, sections, figures) + basic_chunks(pages)
    vectors, embedded = await vectors_for(conn, chunks)
    log(f"{len(chunks)} chunks, {embedded} new vectors")

    async with conn.transaction():
        # A new file with the same number takes the place of the old one, with all its text.
        old = await (
            await conn.execute(
                "DELETE FROM documents WHERE doc_code = %s RETURNING access_level, status",
                (details.doc_code,),
            )
        ).fetchone()
        old_access, status = old or (None, "active")
        access = access_level or old_access
        if access is None and details.doc_type != "directive":
            problems.append("nobody chose who may read this workshop document")
        document_id = await save_document(
            conn, path, sha256, len(pages), details, others, card, access or "technician", status
        )
        await save_applicability(conn, document_id, details)
        section_ids = await save_sections(conn, document_id, sections)
        figure_ids = await save_figures(conn, document_id, figures)
        await save_chunks(conn, document_id, chunks, vectors, section_ids, figure_ids)
        await save_links(conn, document_id, details)
        await conn.execute(
            "UPDATE documents SET ingest_status = 'needs_review', ingest_error = %s WHERE id = %s",
            ("\n".join(problems) or None, document_id),
        )
    return Result(details.doc_code, False, problems, usages, len(chunks), embedded)


async def vectors_for(conn: AsyncConnection, chunks: list[ChunkRow]) -> tuple[list[str], int]:
    """Use the saved vector when the same text already has one. Embed only the rest."""
    hashes = [c.content_hash for c in chunks]
    rows = await (
        await conn.execute(
            "SELECT DISTINCT ON (content_hash) content_hash, embedding::text FROM chunks "
            "WHERE embed_model = %s AND content_hash = ANY(%s)",
            (settings.embed_model, hashes),
        )
    ).fetchall()
    known: dict[str, str] = dict(rows)
    new = {c.content_hash: c.embed_text for c in chunks if c.content_hash not in known}
    vectors = await embed(list(new.values()))
    known |= {h: json.dumps(v) for h, v in zip(new, vectors, strict=True)}
    return [known[h] for h in hashes], len(new)


# ---------- One function for each table ----------


async def save_document(
    conn: AsyncConnection,
    path: Path,
    sha256: str,
    page_count: int,
    details: DocumentDetails,
    others: list[str],
    card: dict | None,
    access: str,
    status: str,
) -> int:
    full_path = path.resolve()
    inside = full_path.is_relative_to(BACKEND)
    row = await (
        await conn.execute(
            """INSERT INTO documents (doc_code, other_codes, title, doc_type, published_on,
                   effective_on, card, status, access_level, file_path, sha256, page_count,
                   ingest_status)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'processing')
               RETURNING id""",
            (
                details.doc_code,
                others,
                details.title,
                details.doc_type,
                details.published_on,
                details.effective_on,
                json.dumps(card) if card else None,
                status,
                access,
                str(full_path.relative_to(BACKEND) if inside else full_path),
                sha256,
                page_count,
            ),
        )
    ).fetchone()
    return row[0]


async def save_applicability(
    conn: AsyncConnection, document_id: int, details: DocumentDetails
) -> None:
    rows = []
    for applies in details.applies_to:
        for printed in applies.serials or [None]:
            prefix, low, high = split_range(printed)[:3] if printed else ("", None, None)
            rows.append((document_id, applies.model, prefix, low, high, applies.only_if))
    async with conn.cursor() as cur:
        await cur.executemany(
            """INSERT INTO document_applicability
                   (document_id, model, serial_prefix, serial_from, serial_to, only_if)
               VALUES (%s, %s, %s, %s, %s, %s)""",
            rows,
        )


async def save_sections(
    conn: AsyncConnection, document_id: int, sections: list[Section]
) -> dict[str, int]:
    ids = {}
    for section in sections:
        pages = [b.page for b in section.blocks]
        row = await (
            await conn.execute(
                """INSERT INTO sections
                       (document_id, section_ref, heading, content, page_from, page_to)
                   VALUES (%s, %s, %s, %s, %s, %s) RETURNING id""",
                (
                    document_id,
                    section.ref,
                    section.heading,
                    section_text(section),
                    min(pages),
                    max(pages),
                ),
            )
        ).fetchone()
        ids[section.ref] = row[0]
    return ids


async def save_figures(conn: AsyncConnection, document_id: int, figures: list[Figure]) -> list[int]:
    ids = []
    for figure in figures:
        row = await (
            await conn.execute(
                """INSERT INTO figures (document_id, kind, label, page, bbox, image_path, ai_text)
                   VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                (
                    document_id,
                    figure.read.kind,
                    figure.label,
                    figure.picture.page,
                    list(figure.picture.bbox),
                    figure.image_path,
                    figure.read.text,
                ),
            )
        ).fetchone()
        ids.append(row[0])
    return ids


async def save_chunks(
    conn: AsyncConnection,
    document_id: int,
    chunks: list[ChunkRow],
    vectors: list[str],
    section_ids: dict[str, int],
    figure_ids: list[int],
) -> None:
    rows, position = [], {"full": 0, "basic": 0}
    for chunk, vector in zip(chunks, vectors, strict=True):
        rows.append(
            (
                document_id,
                section_ids.get(chunk.section_ref),
                None if chunk.figure is None else figure_ids[chunk.figure],
                chunk.pipeline,
                position[chunk.pipeline],
                chunk.content,
                chunk.context_line,
                find_codes(f"{chunk.context_line} {chunk.content}"),
                chunk.page,
                list(chunk.bbox) if chunk.bbox else None,
                chunk.content_hash,
                settings.embed_model,
                vector,
            )
        )
        position[chunk.pipeline] += 1
    async with conn.cursor() as cur:
        await cur.executemany(
            """INSERT INTO chunks (document_id, section_id, figure_id, pipeline, chunk_index,
                   content, context_line, codes, page, bbox, content_hash, embed_model, embedding)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::vector)""",
            rows,
        )


async def save_links(conn: AsyncConnection, document_id: int, details: DocumentDetails) -> None:
    """Saved as 'suggested'. A link has no effect until a person approves it."""
    for link in details.replaces:
        await conn.execute(
            """INSERT INTO supersessions (new_document_id, old_doc_code, summary)
               VALUES (%s, %s, %s) ON CONFLICT DO NOTHING""",
            (document_id, link.old_code, link.summary),
        )
