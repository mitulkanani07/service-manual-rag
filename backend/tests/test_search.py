"""The hybrid search in SQL: serial limits, wrong model, exact codes and strange questions."""

import json
from datetime import date

import psycopg
import pytest

from app.checks import find_codes
from app.retrieval import Airplane, hybrid_search

TODAY = date(2026, 12, 28)
RAVI = Airplane("172R", "17280500", as_of=TODAY)


@pytest.fixture
def search(db):
    """Returns {notice number: the piece that was found}, best first."""

    def run(airplane: Airplane, question: str, embedding=(0.1,) * 768) -> dict[str, dict]:
        async def work(conn):
            rows = await hybrid_search(
                conn,
                airplane,
                question=question,
                embedding=list(embedding),
                codes=find_codes(question),
            )
            codes = dict(
                await (await conn.execute("SELECT id, doc_code FROM documents")).fetchall()
            )
            return {codes[row["document_id"]]: row for row in rows}

        return db(work)

    return run


@pytest.mark.parametrize(
    ("serial", "right", "wrong"),
    [("17281572", "2012-02-02", "2013-03-15"), ("17281573", "2013-03-15", "2012-02-02")],
)
def test_one_serial_number_further_is_another_notice(search, serial, right, wrong):
    found = search(Airplane("172R", serial, as_of=TODAY), "fuel return line")
    assert right in found and wrong not in found


def test_an_unknown_model_finds_nothing(search):
    assert search(Airplane("999X", "17280500", as_of=TODAY), "Oil pressure switch 83278") == {}


def test_an_exact_part_number_beats_a_closer_meaning(search, test_db):
    with psycopg.connect(test_db) as conn:
        [other] = conn.execute(
            """SELECT c.embedding::text FROM chunks c JOIN documents d ON d.id = c.document_id
               WHERE d.doc_code = '2001-06-17'"""
        ).fetchone()
    vector = json.loads(other)  # by meaning alone, this other notice is the best
    found = search(RAVI, "zzz 83278", vector)
    assert found["2001-06-17"]["semantic_rank"] == 1 and found["2001-06-17"]["keyword_rank"] is None
    assert found["2013-11-11"]["keyword_rank"] == 1
    assert next(iter(found)) == "2013-11-11"


@pytest.mark.parametrize("question", ["", "???", "the of and"])
def test_a_question_without_words_still_searches_by_meaning(search, question):
    found = search(RAVI, question)
    assert "2013-11-11" in found
    assert all(row["keyword_rank"] is None for row in found.values())


@pytest.mark.parametrize(
    "question",
    ["'; DROP TABLE chunks; --", "' OR 1=1 --", "a\\b 'c' & | ! ( ) : *", "%s %(model)s {83278}"],
)
def test_sql_in_a_question_is_only_text(search, question):
    assert set(search(RAVI, question)) == set(search(RAVI, ""))
