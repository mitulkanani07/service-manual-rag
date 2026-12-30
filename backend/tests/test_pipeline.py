"""The basic pipeline with a fake Gemini, so the tests are free and always the same."""

import asyncio
import json

import psycopg
import pytest
from psycopg.rows import dict_row

from app import pipeline
from app.gemini import Usage
from app.pipeline import NOT_FOUND_TEXT, Ask, run_pipeline

QUESTION = Ask("Do I have to replace my oil switch 83278?", "172R", "17280500")


@pytest.fixture
def ask(db, monkeypatch):
    """Copies the test chunks to 'basic' and lets the fake Gemini say the given parts."""

    def run(parts: list[str]):
        prompts = []

        async def fake_embed(texts):
            return [[1.0] * 768 for _ in texts]

        async def fake_stream(model, system, prompt, thinking="low"):
            prompts.append(prompt)
            for part in parts:
                yield part
            yield Usage(model, 1000, 100)

        monkeypatch.setattr(pipeline, "embed", fake_embed)
        monkeypatch.setattr(pipeline, "stream_text", fake_stream)

        async def work(conn: psycopg.AsyncConnection):
            events = [event async for event in run_pipeline(conn, QUESTION)]
            async with conn.cursor(row_factory=dict_row) as cur:
                await cur.execute("SELECT * FROM query_runs")
                return events, await cur.fetchall(), prompts[0]

        return db(work, "UPDATE chunks SET pipeline = 'basic'")

    return run


def text_on_screen(events) -> str:
    return "".join(data["text"] for name, data in events if name == "token")


def test_answer_is_streamed_and_saved(ask):
    events, rows, prompt = ask(["Yes", ", replace it every 3,000 ", "flying hours [S1]."])
    answer = "Yes, replace it every 3,000 flying hours [S1]."
    assert text_on_screen(events) == answer
    [row] = rows
    assert (row["outcome"], row["answer"], row["input_tokens"]) == ("answered", answer, 1000)
    assert row["cost_usd"] > 0
    assert [c["source"] for c in row["citations"]] == ["S1"]
    assert [s["name"] for s in row["trace"]["steps"]] == ["embed", "search", "answer"]
    assert "Cessna 172R, serial number 17280500" in prompt
    json.dumps(events)  # Phase 9 sends the events as JSON


def test_not_found_never_reaches_the_screen(ask):
    events, rows, _ = ask(["NOT", "_FO", "UND"])
    assert text_on_screen(events) == NOT_FOUND_TEXT
    assert rows[0]["outcome"] == "not_found"
    assert rows[0]["citations"] == []


def test_short_answer_is_shown(ask):
    events, _, _ = ask(["Yes [S1]"])
    assert text_on_screen(events) == "Yes [S1]"


def test_sources_are_newest_first(ask):
    _, _, prompt = ask(["Yes [S1]"])
    dates = [line.split('effective="')[1][:10] for line in prompt.splitlines() if "<source" in line]
    assert len(dates) == 5
    assert dates == sorted(dates, reverse=True)


def test_other_pipelines_do_not_exist_yet():
    async def go():
        async for _ in run_pipeline(None, Ask("Why?", "172R", "17280500", "full")):
            pass

    with pytest.raises(ValueError, match="not built yet"):
        asyncio.run(go())
