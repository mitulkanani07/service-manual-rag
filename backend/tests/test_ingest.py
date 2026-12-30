"""Ingestion steps that need no AI. No test in this file calls Gemini."""

from datetime import date
from pathlib import Path

import pytest

from app import ingest
from app.gemini import Usage
from app.ingest import (
    Applies,
    DocumentDetails,
    Replaces,
    basic_chunks,
    check_details,
    other_numbers,
    read_pages,
    section_text,
    split_range,
)
from app.parse import parse_pdf

PDFS = Path(__file__).parent.parent / "sample" / "pdfs"
TEXT = """Federal Register / Vol. 1 / Monday, May 5, 2014. AD 2014-01-01 supersedes AD 2010-02-02.
Models 172R, serial numbers 17280001 through 17280100; FR172J, FR17200531 through 17200590.
This AD is effective June 9, 2014."""


def details(**changes) -> DocumentDetails:
    form = {
        "doc_code": "2014-01-01",
        "title": "Test",
        "doc_type": "directive",
        "published_on": date(2014, 5, 5),
        "effective_on": date(2014, 6, 9),
        "applies_to": [Applies(model="172R", serials=["17280001-17280100"], only_if=None)],
        "replaces": [Replaces(old_code="2010-02-02", summary="")],
    }
    return DocumentDetails(**(form | changes))


def test_a_correct_form_has_no_problems():
    assert check_details(details(), TEXT) == []


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({"doc_code": "2014-01-02"}, "notice number 2014-01-02"),
        ({"effective_on": date(2014, 6, 10)}, "start date 2014-06-10"),
        ({"replaces": [Replaces(old_code="2010-02-03", summary="")]}, "2010-02-03"),
        ({"applies_to": []}, "no airplanes"),
        ({"applies_to": [Applies(model="172Z", serials=[], only_if=None)]}, "model 172Z"),
        (
            {"applies_to": [Applies(model="172R", serials=["17280001-17280999"], only_if=None)]},
            "17280999 is not in the document",
        ),
        (
            {
                "applies_to": [
                    Applies(model="FR172J", serials=["FR17200531-17200590"], only_if=None)
                ]
            },
            "different letters",
        ),
    ],
)
def test_wrong_values_are_found(changes, problem):
    assert any(problem in p for p in check_details(details(**changes), TEXT))


def test_split_range():
    assert split_range("172S8001-172S8324") == ("172S", 8001, 8324, True)
    assert split_range("17281130") == ("", 17281130, 17281130, True)
    assert split_range("FR17200531-17200590") == ("FR", 17200531, 17200590, False)


def test_the_wrong_number_in_a_notice_is_kept():
    sections, _ = parse_pdf(str(PDFS / "AD-2001-06-17.pdf"))
    assert other_numbers("2001-06-17", sections) == ["2001-06-14"]


def test_table_rows_stay_on_their_own_lines():
    sections, _ = parse_pdf(str(PDFS / "SHOP-PRICES.pdf"))
    assert "Engine work | $136 | 2 hours" in section_text(sections[1]).splitlines()


def test_basic_chunks_overlap_and_know_their_page():
    chunks = basic_chunks(["a" * 900, "b" * 900])
    assert [c.page for c in chunks] == [1, 1, 2]
    assert all(len(c.content) <= 1000 for c in chunks)


def test_only_pdf_files_are_read(tmp_path):
    (file := tmp_path / "fake.pdf").write_bytes(b"hello")
    with pytest.raises(ValueError, match="not a PDF"):
        read_pages(file)


JOBS = PDFS / "SHOP-JOBS.pdf"


@pytest.fixture
def fake_gemini(monkeypatch):
    """Answers like Gemini, without a call. Counts how many texts were embedded."""
    embedded = []

    async def generate_json(model, system, prompt, schema, **options):
        form = details(doc_code="SHOP-JOBS", doc_type="shop_note", replaces=[])
        return form, Usage(model)

    async def embed(texts):
        embedded.extend(texts)
        return [[0.1] * 768 for _ in texts]

    monkeypatch.setattr(ingest, "generate_json", generate_json)
    monkeypatch.setattr(ingest, "embed", embed)
    return embedded


async def count(conn, table: str) -> int:
    sql = f"SELECT count(*) FROM {table} t JOIN documents d ON d.id = t.document_id "
    row = await (await conn.execute(sql + "WHERE d.doc_code = 'SHOP-JOBS'")).fetchone()
    return row[0]


def test_the_same_file_is_skipped_and_a_new_load_leaves_no_old_text(db, fake_gemini):
    async def work(conn):
        first = await ingest.ingest_file(conn, JOBS, "manager")
        chunks, new_vectors = await count(conn, "chunks"), len(fake_gemini)
        assert (await ingest.ingest_file(conn, JOBS)).skipped
        again = await ingest.ingest_file(conn, JOBS, force=True)
        assert first.chunks == again.chunks == chunks == await count(conn, "chunks")
        assert new_vectors == chunks and again.embedded == 0  # saved vectors are used again
        row = await conn.execute(
            "SELECT access_level, ingest_status FROM documents WHERE doc_code = 'SHOP-JOBS'"
        )
        assert await row.fetchone() == ("manager", "needs_review")  # still private

    db(work)


def test_a_failure_leaves_no_half_document(db, fake_gemini, monkeypatch):
    async def broken(*args):
        raise RuntimeError("the last step failed")

    async def work(conn):
        monkeypatch.setattr(ingest, "save_links", broken)
        with pytest.raises(RuntimeError):
            await ingest.ingest_file(conn, JOBS)
        row = await conn.execute("SELECT count(*) FROM documents WHERE doc_code = 'SHOP-JOBS'")
        assert await row.fetchone() == (0,)

    db(work)
