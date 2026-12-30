"""PDF -> sections with page numbers and positions. No AI is used here."""

import re
from collections.abc import Iterable
from dataclasses import dataclass, field, replace

import pdfplumber

Box = tuple[float, float, float, float]  # x0, top, x1, bottom in PDF points

MARGINS = (40, 48, 580, 755)  # the real text of a page. Outside: page header and print marks.
CID = re.compile(r"\(cid:(\d+)\)")  # very old files store character numbers, not letters
CID_SPECIAL = {39: "'", 96: "'", 169: "'", 170: '"', 177: "-", 186: '"', 208: "-"}
SAME = str.maketrans({"–": "-", "—": "-", "−": "-", "‘": "'", "’": "'", "“": '"', "”": '"'})

NOTICE_END = re.compile(r"^\[FR Doc")
RULE_START = re.compile(
    r"^(\d{4}-\d{2}-\d{2} (The )?(Cessna|Textron)|Cessna Aircraft Company: \d{4}-)"
)
LETTER = re.compile(r"^\(([a-z])\) ?")


@dataclass
class Block:
    text: str
    page: int
    bbox: Box
    is_table: bool = False
    is_heading: bool = False


@dataclass
class Section:
    ref: str  # "(g)" in the rule, "P3" in the background text before the rule
    heading: str
    blocks: list[Block] = field(default_factory=list)


@dataclass
class Picture:
    page: int
    bbox: Box  # a drawing, or a table that was saved as a picture


def _clean(chars: list[dict]) -> str:
    """One kind of dash and quote, so '0500118–49' and '0500118-49' are the same."""
    text, last = "", None
    for char in chars:
        if last and char["x0"] - last["x1"] > 1.5 and not text.endswith(" "):
            text += " "
        text += CID.sub(lambda m: CID_SPECIAL.get(int(m[1]), chr(int(m[1]))), char["text"])
        last = char
    text = re.sub(r"\.{4,}", " | ", text.translate(SAME))  # dots between two columns
    text = re.sub(r"\bl72S(?=\d)", "172S", text)  # typing mistake in two real notices
    return re.sub(r"[ \t]+", " ", text).strip()


def _union(boxes: Iterable[Box]) -> Box:
    x0, top, x1, bottom = zip(*boxes, strict=True)
    return min(x0), min(top), max(x1), max(bottom)


def join_lines(lines: list[str], is_table: bool = False) -> str:
    """Join printed lines again without breaking words or part numbers."""
    text = ""
    for line in lines:
        if is_table and re.search(r"(^|[ (])[A-Za-z]+-$", text) and line[:1].islower():
            text = text[:-1] + line  # narrow table cells split words: 're-' + 'quired'
        elif text.endswith("/") or re.search(r"[a-z0-9]-$", text) and line[:1].islower():
            text += line  # 'P/' + 'N', 'time-in-' + 'service'
        elif re.search(r"[A-Z0-9]-$", text) and re.match(r"[A-Z0-9]", line):
            text += line  # part number cut in two: 'MC0543022-' + '2C'
        else:
            text = f"{text} {line}".strip()
    return text


def _read_lines(path: str) -> tuple[list[Block], list[Picture]]:
    """Lines in the order they are stored in the file. In Federal Register files this is
    the reading order, so we do not need to guess the three columns."""
    lines: list[Block] = []
    pictures: list[Picture] = []
    left, top, right, bottom = MARGINS
    with pdfplumber.open(path) as pdf:
        for number, page in enumerate(pdf.pages, start=1):
            boxes = [
                (i["x0"], i["top"], i["x1"], i["bottom"])
                for i in page.images
                if i["width"] > 100 and i["height"] > 100
            ]
            pictures += [Picture(number, box) for box in boxes]
            line: list[dict] = []

            def flush(line: list[dict], number: int = number) -> None:
                real = [c for c in line if c["text"].strip()]
                if real and (text := _clean(line)):
                    box = _union((c["x0"], c["top"], c["x1"], c["bottom"]) for c in real)
                    fonts = [c["fontname"].split("+")[-1] for c in real]
                    bold = sum(f.endswith("Bold") for f in fonts) > 0.9 * len(fonts)
                    # Notices from 2000 to 2005 use questions in italics as headings.
                    italic = fonts[0].endswith("Italic") and (
                        text[0] == "(" or text[0].isupper() or bool(lines) and lines[-1].is_heading
                    )
                    is_table = fonts[0] in ("Helvetica", "Helvetica-Oblique")
                    lines.append(
                        Block(
                            text,
                            number,
                            box,
                            is_table,
                            (bold or italic)
                            and "Helvetica" not in fonts[0]
                            and not re.search(r"www\.|@|https?:|_", text),
                        )
                    )

            for char in page.chars:
                if not (left <= char["x0"] <= right and top <= char["top"] <= bottom):
                    continue
                # Some pictures hide unreliable text behind them. Gemini reads the picture instead.
                if any(b[0] <= char["x0"] <= b[2] and b[1] <= char["top"] <= b[3] for b in boxes):
                    continue
                if line and (
                    abs(char["bottom"] - line[-1]["bottom"]) > 3
                    or char["x0"] < line[-1]["x0"] - 3
                    or char["x0"] > line[-1]["x1"] + 25
                ):
                    flush(line)
                    line = []
                line.append(char)
            flush(line)
    return lines, pictures


def _cut_notice(lines: list[Block], maker: str) -> list[Block]:
    """The first and last page also show other notices. Keep only the one about our maker."""
    parts: list[list[Block]] = [[]]
    for line in lines:
        parts[-1].append(line)
        if NOTICE_END.match(line.text):
            parts.append([])
    return max(parts, key=lambda part: sum(len(re.findall(maker, b.text)) for b in part))


def _table_rows(lines: list[Block]) -> list[Block]:
    """Table lines -> one block for each row, with ' | ' between the cells."""
    left = min(line.bbox[0] for line in lines)
    rows: list[list[list[Block]]] = []
    for line in lines:
        cell = rows[-1][-1] if rows else None
        if (
            cell
            and line.page == cell[-1].page
            and abs(line.bbox[0] - cell[0].bbox[0]) < 30
            and line.bbox[1] > cell[-1].bbox[1]
        ):
            cell.append(line)  # next line of the same cell
        elif not rows or line.bbox[0] < left + 30:
            rows.append([[line]])  # back to the first column: new row
        else:
            rows[-1].append([line])  # next column
    return [
        Block(
            " | ".join(join_lines([b.text for b in cell], is_table=True) for cell in row),
            row[0][0].page,
            _union(b.bbox for cell in row for b in cell if b.page == row[0][0].page),
            is_table=True,
        )
        for row in rows
    ]


def parse_pdf(path: str, maker: str = "Cessna|Textron") -> tuple[list[Section], list[Picture]]:
    """Return the sections of one notice, plus the pictures that Gemini must read."""
    lines, pictures = _read_lines(path)
    lines = _cut_notice(lines, maker)
    sections = [Section("P0", "Notice details")]
    in_rule, signed, last_was_heading, next_letter = False, False, False, "a"

    for line in lines:
        signed = signed or line.text.startswith("Issued in ")
        if RULE_START.match(line.text):
            in_rule, last_was_heading = True, False
            sections.append(Section("rule", line.text, [line]))
            continue
        letter = LETTER.match(line.text)
        starts_paragraph = bool(
            in_rule and letter and letter[1] == next_letter and not line.is_table
        )
        if starts_paragraph:
            next_letter = chr(ord(next_letter) + 1)
        if line.is_heading and not signed:
            title, question, rest = line.text.partition("?")
            line = replace(line, text=title + question)
            if last_was_heading and not starts_paragraph:
                sections[-1].heading = join_lines([sections[-1].heading, line.text])
            else:
                sections.append(Section("", line.text))
            last_was_heading = True
            if rest.strip(" :"):  # the answer starts on the same line as the question
                sections[-1].blocks.append(replace(line, text=rest.strip(" :")))
                last_was_heading = False
        elif starts_paragraph and not last_was_heading:
            sections.append(Section("", sections[-1].heading, [line]))
        else:
            sections[-1].blocks.append(line)
            last_was_heading = False
        if starts_paragraph:
            sections[-1].ref = f"({letter[1]})"
            last_was_heading = last_was_heading and line.is_heading

    for number, section in enumerate(sections):
        section.ref = section.ref or f"P{number}"  # also when a notice uses a letter twice
        section.blocks = _merge_tables(section.blocks)
        text = join_lines([b.text for b in section.blocks[:4]])
        if question := re.match(r"\([a-z]\) ([A-Z][^?.]{5,120}\?)", text):
            section.heading = question[1]  # 2001 style: the heading is a normal question
    return [s for s in sections if s.blocks], pictures


def _merge_tables(blocks: list[Block]) -> list[Block]:
    merged: list[Block] = []
    table: list[Block] = []
    for block in [*blocks, None]:
        if block and block.is_table:
            table.append(block)
            continue
        if table:
            merged += _table_rows(table)
            table = []
        if block:
            merged.append(block)
    return merged


@dataclass
class Chunk:
    text: str
    page: int
    bbox: Box


def chunk_section(section: Section, max_chars: int = 900) -> list[Chunk]:
    """Join lines up to max_chars. A chunk stays in one column of one page, so one highlight
    box is enough. A long table is cut only between rows, and each part repeats the header."""
    chunks: list[Chunk] = []
    group: list[Block] = []
    header: Block | None = None

    def flush() -> None:
        if group:
            text = (
                "\n".join(b.text for b in group)
                if group[-1].is_table
                else join_lines([b.text for b in group])
            )
            chunks.append(
                Chunk(text, group[0].page, _union(b.bbox for b in group if b.page == group[0].page))
            )
            group.clear()

    for block in section.blocks:
        if group:
            last = group[-1]
            same_place = (
                block.page == last.page
                and block.is_table == last.is_table
                and (block.is_table or abs(block.bbox[0] - last.bbox[0]) < 60)
            )
            too_long = sum(len(b.text) for b in group) + len(block.text) > max_chars
            only_header = block.is_table and group == [header]
            if not same_place or (too_long and not only_header):
                flush()
                if block.is_table and last.is_table and header:
                    # The header is repeated as text only. The highlight shows the real rows.
                    group.append(replace(header, page=block.page, bbox=block.bbox))
        if block.is_table and not (group and group[-1].is_table):
            header = block
        group.append(block)
    flush()
    return chunks
