"""The short text that the owner sees first. Gemini is replaced by a fake one."""

import asyncio

from app import ingest
from app.gemini import Usage
from app.ingest import Short, write_short

CARD = {
    "danger": "The engine can lose all oil.",
    "actions": [
        {
            "do": "Replace oil pressure switch 83278.",
            "deadline": "Every 3,000 flying hours",
            "parts": ["83278"],
            "section_ref": "(g)(5)",
        }
    ],
}


def write(monkeypatch, *often: str) -> tuple:
    """Every call of the fake Gemini gives the next interval."""
    prompts, left = [], list(often)

    async def fake(model, system, prompt, schema):
        prompts.append(prompt)
        short = Short(
            name="Oil pressure switch",
            todo="Replace the switch.",
            how_often=left.pop(0),
            why="The engine can lose all oil.",
            place="oil pressure switch",
        )
        return short, Usage(model, 1, 1)

    monkeypatch.setattr(ingest, "generate_json", fake)
    short, problems, _ = asyncio.run(write_short("Oil switch", CARD))
    return short, problems, prompts


def test_a_correct_text_needs_one_call(monkeypatch):
    short, problems, prompts = write(monkeypatch, "Every 3,000 flying hours")
    assert (short.how_often, problems, len(prompts)) == ("Every 3,000 flying hours", [], 1)


def test_a_wrong_number_gives_a_second_try(monkeypatch):
    short, problems, prompts = write(
        monkeypatch, "Every 4,000 flying hours", "Every 3,000 flying hours"
    )
    assert (short.how_often, problems, len(prompts)) == ("Every 3,000 flying hours", [], 2)
    assert "4000" in prompts[1]


def test_two_wrong_numbers_wait_for_a_person(monkeypatch):
    _, [problem], _ = write(monkeypatch, "Every 4,000 flying hours", "Every 5,000 flying hours")
    assert problem.startswith("short text:") and "5000" in problem
