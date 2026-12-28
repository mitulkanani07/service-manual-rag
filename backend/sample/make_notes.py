"""Build the two fictional workshop PDFs. Run: uv run python sample/make_notes.py"""

from pathlib import Path
from xml.sax.saxutils import escape

import yaml
from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

NOTICE = (
    "Fictional document made for a software demo. It does not come from the FAA. "
    "Do not use it for real maintenance."
)
# Same idea as the official files: text in a serif font, tables in Helvetica. One parser reads both.
TITLE = ParagraphStyle("title", fontName="Times-Bold", fontSize=18, leading=24, spaceAfter=8)
HEAD = ParagraphStyle(
    "head", fontName="Times-Bold", fontSize=13, leading=18, spaceBefore=12, keepWithNext=1
)
BODY = ParagraphStyle("body", fontName="Times-Roman", fontSize=11, leading=15, spaceAfter=5)
CELL = ParagraphStyle("cell", fontName="Helvetica", fontSize=9.5, leading=12)
WARNING = ParagraphStyle("warning", parent=BODY, textColor=colors.firebrick)


def paragraph(text: str, style: ParagraphStyle = BODY) -> Paragraph:
    return Paragraph(escape(str(text)), style)


def build_table(rows: list[list]) -> Table:
    table = Table([[paragraph(cell, CELL) for cell in row] for row in rows], repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("BACKGROUND", (0, 0), (-1, 0), colors.whitesmoke),
            ]
        )
    )
    return table


def build_pdf(doc: dict, out: Path) -> None:
    story = [
        paragraph(doc["title"], TITLE),
        paragraph(NOTICE, WARNING),
        paragraph(f"Document: {doc['doc_code']}"),
        paragraph(f"Published: {doc['published_on']:%d %B %Y}"),
    ]
    for section in doc["sections"]:
        story.append(paragraph(f"{section['ref']} {section['heading']}", HEAD))
        story += [paragraph(text) for text in section.get("text", [])]
        if rows := section.get("table"):
            story += [Spacer(1, 6), build_table(rows), Spacer(1, 6)]
    # invariant=1 leaves out the build time, so the same text always gives the same file.
    SimpleDocTemplate(str(out), pagesize=LETTER, title=doc["title"], invariant=1).build(story)


def main() -> None:
    root = Path(__file__).parent
    notes = yaml.safe_load((root / "shop_notes.yaml").read_text(encoding="utf-8"))
    for doc in notes["documents"]:
        target = root / "pdfs" / f"{doc['doc_code']}.pdf"
        build_pdf(doc, target)
        print(target.name)


if __name__ == "__main__":
    main()
