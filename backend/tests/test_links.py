"""A person approves each link. These checks stop a wrong approval."""

import pytest
import typer
from typer.testing import CliRunner

from app.cli import ask_choice
from app.links import decide_link, find_proof, load_links

SENTENCE = """
    INSERT INTO sections (document_id, section_ref, heading, content, page_from, page_to)
    SELECT id, '(b)', '(b)', 'This AD supersedes AD\n2000–04–01, Amendment 39.', 2, 2
    FROM documents WHERE doc_code = '2013-11-11'"""
UNDECIDED = "UPDATE supersessions SET review_status = 'suggested'"


def link_after(db, *changes: str) -> dict:
    [link] = db(lambda c: load_links(c, ["2000-04-01"]), SENTENCE, UNDECIDED, *changes)
    return link


def test_a_good_link_shows_its_proof(db):
    link = link_after(db)
    assert link["proof"] == "This AD supersedes AD 2000-04-01"
    assert link["problems"] == []


def test_proof_needs_the_right_number_and_word():
    assert find_proof(["This AD supersedes AD 2000-04-011."], "2000-04-01") == ""
    assert find_proof(["This AD supersedes X. See AD 2000-04-01."], "2000-04-01") == ""
    assert find_proof(["AD 2000-04-01 is only mentioned."], "2000-04-01") == ""
    texts = ["We plan to supersede AD 87-20-03 R2.", "(b) This AD supersedes AD 87-20-03 R2."]
    assert find_proof(texts, "87-20-03 R2") == "This AD supersedes AD 87-20-03 R2"


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ("DELETE FROM sections", "does not say that it supersedes"),
        (
            "UPDATE documents SET effective_on = '2000-03-11' WHERE doc_code = '2013-11-11'",
            "does not start later",
        ),
        (
            "UPDATE documents SET access_level = 'manager' WHERE doc_code = '2013-11-11'",
            "technicians can read the old notice but not the new one",
        ),
    ],
)
def test_a_bad_link_cannot_be_approved(db, change, problem):
    async def work(conn):
        [link] = await load_links(conn, ["2000-04-01"])
        assert problem in link["problems"][0]
        with pytest.raises(ValueError, match="cannot be approved"):
            await decide_link(conn, link, "approved")
        await decide_link(conn, link, "rejected")
        [link] = await load_links(conn, ["2000-04-01"])
        assert link["review_status"] == "rejected"

    db(work, SENTENCE, UNDECIDED, change)


def test_the_question_accepts_only_the_choices():
    app = typer.Typer()
    app.command()(lambda: typer.echo(f"got {ask_choice('Decision', ['approve', 'skip'])}"))
    result = CliRunner().invoke(app, input="yes\nApprove\n")
    assert result.exit_code == 0
    assert "Please type one of the words." in result.output and "got approve" in result.output
