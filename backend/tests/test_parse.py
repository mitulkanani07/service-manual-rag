"""The parser must work on all 15 real notices, not only on one."""

import re
from functools import cache
from pathlib import Path

from app.parse import chunk_section, parse_pdf

PDFS = Path(__file__).parent.parent / "sample" / "pdfs"


@cache
def parsed(code: str):
    return parse_pdf(str(PDFS / f"AD-{code}.pdf"))


def text_of(code: str, *refs: str) -> str:
    sections, _ = parsed(code)
    return " ".join(b.text for s in sections if not refs or s.ref in refs for b in s.blocks)


def test_every_notice_has_all_its_paragraphs(key):
    for notice in key["notices"]:
        refs = [s.ref for s in parsed(notice["code"])[0]]
        letters = [r for r in refs if re.fullmatch(r"\([a-z]\)", r)]
        assert "rule" in refs and len(refs) == len(set(refs)), notice["code"]
        assert letters == [f"({chr(97 + i)})" for i in range(len(letters))], notice["code"]
        assert len(letters) >= 7, notice["code"]


def test_serial_numbers_are_in_the_applicability_paragraph(key):
    for notice in key["notices"]:
        if notice["code"] == "2020-18-01":
            continue  # this table is a picture
        ref = "(a)" if notice["code"] in ("2000-04-01", "2001-06-17", "2001-23-03") else "(c)"
        text = text_of(notice["code"], ref)
        for rule in notice["applies_to"]:
            for item in rule["serials"] if rule["serials"] != "all" else []:
                first = str(item).split("-")[0]
                assert first in text, f"{notice['code']}: {first}"


def test_other_notices_on_the_same_page_are_removed():
    assert "Boeing" not in text_of("2000-04-01")
    assert "Piper" not in text_of("2005-13-10")


def test_cut_words_and_part_numbers_are_joined():
    text = text_of("2008-03-02")
    assert "MC0543022-2C" in text and "required in paragraph" in text and "re- quired" not in text


def test_pictures_are_found():
    assert [p.page for p in parsed("2011-10-09")[1]] == [6, 7, 7, 8]
    assert [p.page for p in parsed("2020-18-01")[1]] == [4, 5]


def test_long_tables_repeat_their_header():
    section = next(s for s in parsed("2001-06-17")[0] if s.ref == "(d)")
    tables = [c.text for c in chunk_section(section) if " | " in c.text]
    assert len(tables) == 4
    assert all(t.startswith("Action | Compliance time | Special instructions") for t in tables)


def test_the_same_parser_reads_our_workshop_notes():
    sections, _ = parse_pdf(str(PDFS / "SHOP-PRICES.pdf"))
    assert [s.heading for s in sections][1:] == [
        "1 Labor prices",
        "2 Discounts",
        "3 Our own repair promise",
    ]
    assert "Engine work | $136 | 2 hours" in sections[1].blocks[2].text
