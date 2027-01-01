"""Compare what Gemini read with the answer key. Runs only when the documents are loaded.

This reads your real database and changes nothing. The app itself never reads the answer key.
"""

import psycopg
import pytest
from psycopg.rows import dict_row

from app.checks import check_answer
from app.config import settings
from app.ingest import split_range


@pytest.fixture(scope="module")
def loaded() -> dict[str, dict]:
    try:
        with psycopg.connect(settings.database_url, row_factory=dict_row) as conn:
            conn.execute("SET default_transaction_read_only = on")
            documents = conn.execute("SELECT * FROM documents").fetchall()
            for doc in documents:
                doc["rules"] = conn.execute(
                    "SELECT * FROM document_applicability WHERE document_id = %s", (doc["id"],)
                ).fetchall()
                doc["replaces"] = [
                    row["old_doc_code"]
                    for row in conn.execute(
                        "SELECT old_doc_code FROM supersessions WHERE new_document_id = %s",
                        (doc["id"],),
                    )
                ]
    except psycopg.OperationalError:
        pytest.skip("no database")
    if not documents:
        pytest.skip("no documents are loaded")
    return {doc["doc_code"]: doc for doc in documents}


def merged(ranges: list[tuple[str, int, int]]) -> list[tuple[str, int, int]]:
    """Join neighbours, so 1-5 and 6-9 is the same as 1-9."""
    result: list[tuple[str, int, int]] = []
    for prefix, low, high in sorted(set(ranges)):
        if result and result[-1][0] == prefix and low <= result[-1][2] + 1:
            result[-1] = (prefix, result[-1][1], max(high, result[-1][2]))
        else:
            result.append((prefix, low, high))
    return result


def test_every_file_is_loaded(loaded, key):
    codes = {n["code"] for n in key["notices"]} | {"SHOP-JOBS", "SHOP-PRICES"}
    assert set(loaded) == codes


def test_dates_links_and_numbers(loaded, key):
    for notice in key["notices"]:
        doc = loaded[notice["code"]]
        assert doc["published_on"] == notice["published_on"], notice["code"]
        assert doc["effective_on"] == notice["effective_on"], notice["code"]
        assert sorted(doc["replaces"]) == sorted(notice["replaces"]), notice["code"]
        other = [notice["other_code"]] if "other_code" in notice else []
        assert doc["other_codes"] == other, notice["code"]


def test_airplanes(loaded, key):
    """The key lists the 172 family only, so other models are not compared."""
    problems = []
    for notice in key["notices"]:
        rules = loaded[notice["code"]]["rules"]
        expected_models = set()
        for rule in notice["applies_to"]:
            for model in rule.get("models", [rule.get("model")]):
                expected_models.add(model)
                rows = [r for r in rules if r["model"] == model]
                everything = any(r["serial_from"] is None for r in rows)
                got = merged(
                    [(r["serial_prefix"], r["serial_from"], r["serial_to"]) for r in rows]
                    if not everything
                    else []
                )
                wanted = (
                    []
                    if rule["serials"] == "all"
                    else merged([split_range(str(s))[:3] for s in rule["serials"]])
                )
                where = f"{notice['code']} {model}"
                if not rows or everything != (rule["serials"] == "all") or got != wanted:
                    problems.append(f"{where}: got {got or everything}, expected {wanted or 'all'}")
                if any(bool(r["only_if"]) != bool(rule.get("only_if")) for r in rows):
                    problems.append(f"{where}: only_if is {rows[0]['only_if']!r}")
        family = {r["model"] for r in rules if r["model"] and "172" in r["model"]}
        if extra := family - expected_models:
            problems.append(f"{notice['code']}: extra models {sorted(extra)}")
    assert not problems, "\n".join(problems)


def test_the_picture_table_has_readable_text(loaded):
    with psycopg.connect(settings.database_url) as conn:
        text = " ".join(
            row[0]
            for row in conn.execute(
                "SELECT ai_text FROM figures WHERE document_id = %s AND kind = 'table'",
                (loaded["2020-18-01"]["id"],),
            )
        )
    assert "17272885" in text and "FR17200656" in text


def test_every_number_on_a_card_is_in_its_notice(loaded, key):
    """The same check as on the day of the loading, now against the text in the database."""
    with psycopg.connect(settings.database_url) as conn:
        for notice in key["notices"]:
            doc = loaded[notice["code"]]
            [text] = conn.execute(
                """SELECT concat_ws(' ', (SELECT string_agg(content, ' ') FROM sections
                                          WHERE document_id = %(id)s),
                                         (SELECT string_agg(label || ' ' || ai_text, ' ')
                                          FROM figures WHERE document_id = %(id)s))""",
                {"id": doc["id"]},
            ).fetchone()
            words = [doc["card"]["danger"], *doc["card"]["short"].values()]
            for action in doc["card"]["actions"]:
                words += [action["do"], action["deadline"], *action["parts"]]
            problems = check_answer(" ".join(words) + " [S1]", {1: text}, known_text=doc["title"])
            assert problems == [], notice["code"]


def test_only_managers_may_read_the_prices(loaded):
    managers = [code for code, doc in loaded.items() if doc["access_level"] == "manager"]
    assert managers == ["SHOP-PRICES"]
