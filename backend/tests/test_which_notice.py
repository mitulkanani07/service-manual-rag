"""The most important tests: does the right notice win for the right airplane?"""

from datetime import date

import pytest

from app.retrieval import (
    Airplane,
    check_serial,
    hybrid_search,
    my_airplane,
    newest_notices,
    notice_fact,
    split_serial,
    use_newest,
)

TODAY = date(2026, 12, 28)
REPLACE_NEW_SWITCH_NOTICE = """
    INSERT INTO supersessions (new_document_id, old_doc_code, summary, review_status)
    SELECT id, '2013-11-11', '', 'approved' FROM documents WHERE doc_code = '{}'"""
SWITCH = "Oil pressure switch 83278"


def codes(rows: list[dict]) -> list[str]:
    return sorted(row["doc_code"] for row in rows)


def search(airplane: Airplane, **options):
    async def work(conn):
        rows = await hybrid_search(
            conn, airplane, question=SWITCH, embedding=[0.1] * 768, codes=["83278"], **options
        )
        found = await conn.execute(
            "SELECT doc_code FROM unnest(%s::bigint[]) WITH ORDINALITY AS r (id, pos) "
            "JOIN documents d USING (id) ORDER BY pos",
            ([r["document_id"] for r in rows],),
        )
        return [row[0] for row in await found.fetchall()]

    return work


def test_split_serial():
    assert split_serial("172s9491") == ("172S", 9491)
    assert split_serial("17281450") == ("", 17281450)
    assert split_serial("T18208001") == ("T", 18208001)
    with pytest.raises(ValueError):
        split_serial("hello")


def test_every_machine_in_the_answer_key(db, key):
    for machine in key["machines"]:
        airplane = Airplane(machine["model"], machine["serial"], as_of=TODAY)
        rows = db(lambda conn, a=airplane: my_airplane(conn, a))
        assert codes([r for r in rows if not r["only_if"]]) == sorted(machine["applies"]), machine
        assert codes([r for r in rows if r["only_if"]]) == sorted(machine["maybe"]), machine


def test_search_uses_only_the_new_notice(db):
    airplane = Airplane("172R", "17280500", as_of=TODAY)
    assert db(search(airplane))[0] == "2013-11-11"
    assert "2000-04-01" not in db(search(airplane))
    assert "2000-04-01" in db(search(airplane, current_only=False))


def test_old_notice_counts_until_the_new_one_starts(db):
    day_before = Airplane("172R", "17280500", as_of=date(2013, 7, 31))
    first_day = Airplane("172R", "17280500", as_of=date(2013, 8, 1))
    assert "2000-04-01" in codes(db(lambda c: my_airplane(c, day_before)))
    assert "2013-11-11" not in codes(db(lambda c: my_airplane(c, day_before)))
    assert "2000-04-01" not in codes(db(lambda c: my_airplane(c, first_day)))


def test_a_suggested_link_has_no_effect(db):
    airplane = Airplane("172R", "17280500", as_of=TODAY)
    rows = db(
        lambda c: my_airplane(c, airplane), "UPDATE supersessions SET review_status = 'suggested'"
    )
    assert "2000-04-01" in codes(rows)


def test_a_withdrawn_new_notice_does_not_bring_the_old_one_back(db):
    airplane = Airplane("172R", "17280500", as_of=TODAY)
    rows = db(
        lambda c: my_airplane(c, airplane),
        "UPDATE documents SET status = 'withdrawn' WHERE doc_code = '2013-11-11'",
    )
    assert not {"2000-04-01", "2013-11-11"} & set(codes(rows))


def test_old_and_wrong_numbers_lead_to_the_newest_notice(db):
    chain = REPLACE_NEW_SWITCH_NOTICE.format("2020-18-01")
    asked = ["2000-04-01", "2001-06-14", "2012-02-02"]

    def newest(*before: str) -> dict:
        rows = db(lambda c: newest_notices(c, asked, TODAY), *before)
        return {row["asked"]: row["newest"] for row in rows}

    assert newest() == {
        "2000-04-01": "2013-11-11",
        "2001-06-14": "2001-06-17",
    }
    assert newest(chain)["2000-04-01"] == "2020-18-01"


def test_the_day_decides_if_a_number_is_old(db):
    for day, right in [(date(2013, 7, 31), []), (date(2013, 8, 1), ["2013-11-11"])]:
        rows = db(lambda c, d=day: newest_notices(c, ["2000-04-01"], d))
        assert [row["newest"] for row in rows] == right


def test_a_number_without_its_revision_is_found(db):
    [row] = db(lambda c: newest_notices(c, ["87-20-03"], TODAY))
    assert row["newest"] == "2011-10-09"


def test_a_printing_mistake_is_not_a_replaced_notice(db):
    rows = db(lambda c: newest_notices(c, ["2000-04-01", "2001-06-14"], TODAY))
    assert [notice_fact(row) for row in rows] == [
        "2000-04-01 was replaced by 2013-11-11.",
        "2001-06-14 is a wrong number that was printed for 2001-06-17.",
    ]
    text = "Compare 2000–04–01, 2001-06-14 and part 2000-04-01-9"
    assert use_newest(text, rows) == "Compare 2013-11-11, 2001-06-17 and part 2000-04-01-9"


def test_a_loop_does_not_hang(db):
    loop = REPLACE_NEW_SWITCH_NOTICE.format("2000-04-01")
    airplane = Airplane("172R", "17280500", as_of=TODAY)
    rows = db(lambda c: my_airplane(c, airplane), loop)
    assert not {"2000-04-01", "2013-11-11"} & set(codes(rows))
    db(lambda c: newest_notices(c, ["2000-04-01"], TODAY), loop)


def test_a_manager_note_stays_hidden(db):
    secret = "UPDATE documents SET access_level = 'manager' WHERE doc_code = '2013-11-11'"
    for role, visible in [("technician", False), ("manager", True)]:
        airplane = Airplane("172R", "17280500", role=role, as_of=TODAY)
        assert ("2013-11-11" in db(search(airplane), secret)) is visible


def test_wrong_serial_form_is_an_error_not_good_news(db):
    with pytest.raises(ValueError, match="172S are written with 172S"):
        db(lambda c: check_serial(c, Airplane("172S", "17281450")))
    db(lambda c: check_serial(c, Airplane("172S", "172S9500")))
    db(lambda c: check_serial(c, Airplane("172R", "17281450")))
    db(lambda c: check_serial(c, Airplane("172RG", "691")))
    with pytest.raises(ValueError):
        db(lambda c: check_serial(c, Airplane("172RG", "692")))
