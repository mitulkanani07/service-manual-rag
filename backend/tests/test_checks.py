"""The number check and the search for codes. No AI, no database."""

import pytest

from app.checks import check_answer, find_codes

SOURCES = {
    1: "2013-11-11. Replace P/N 83278 at intervals not to exceed 3,000 hours TIS.",
    2: "2000-04-01. P/N 83278 is installed: no further action. Inspect within 25 hours.",
}


def test_correct_answer_passes():
    assert check_answer("Replace switch 83278 every 3,000 hours [S1].", SOURCES) == []


@pytest.mark.parametrize(
    ("answer", "problem"),
    [
        ("Replace it every 3,500 hours [S1].", "number 3500 is not in the cited sources"),
        # The right number, but it stands in the other source.
        ("Replace it every 3,000 hours [S2].", "number 3000 is not in the cited sources"),
        ("Order part 83287 [S1].", "code 83287 is not in the cited sources"),
        ("Replace it every 3,000 hours.", "no citation"),
        ("Replace it [S7].", "unknown source S7"),
    ],
)
def test_a_wrong_answer_is_caught(answer, problem):
    assert problem in check_answer(answer, SOURCES)


def test_step_numbers_and_double_citations_are_allowed():
    answer = "1. Find the part number.\n2. Replace 83278 every 3,000 hours [S1, S2]."
    assert check_answer(answer, SOURCES) == []


def test_numbers_of_the_question_are_allowed():
    answer = "Your switch has 3,200 hours, so replace it [S1]."
    assert check_answer(answer, SOURCES) != []
    assert check_answer(answer, SOURCES, known_text="My switch has 3200 hours") == []


def test_known_limit_a_wrong_sentence_without_a_number_passes():
    """The check compares numbers and codes, not the meaning. That is why every answer also shows
    its source, and why the access rules do not depend on Gemini."""
    assert check_answer("No inspection is needed on any airplane [S1].", SOURCES) == []


def test_codes():
    text = "AD 2013–11–11: 172s, part 0500118-49, mc0543022-2c or 77041. 100-hour check, 40-amp."
    assert find_codes(text) == ["0500118-49", "172S", "2013-11-11", "77041", "MC0543022-2C"]
