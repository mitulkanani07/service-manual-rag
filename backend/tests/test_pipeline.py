"""The pipelines with a fake Gemini, so the tests are free and always the same."""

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


# Two pieces of one paragraph in the new oil switch notice.
TWO_PIECES = """
    WITH section AS (
        INSERT INTO sections (document_id, section_ref, heading, content, page_from, page_to)
        SELECT id, '(g)', '(g) Actions', 'Start of the rule. Replace the oil switch. The end.', 2, 2
        FROM documents WHERE doc_code = '2013-11-11' RETURNING id, document_id
    ), first AS (
        UPDATE chunks c SET section_id = s.id FROM section s WHERE c.document_id = s.document_id
    )
    INSERT INTO chunks (document_id, section_id, pipeline, chunk_index, content, codes, page,
                        content_hash, embed_model, embedding)
    SELECT c.document_id, s.id, 'full', 1, 'Replace the oil switch.', c.codes, 2, '', 'test',
           c.embedding
    FROM chunks c JOIN section s ON s.document_id = c.document_id"""


@pytest.fixture
def ask_hybrid(db, monkeypatch):
    def run(question: Ask, *before: str, role: str = "technician"):
        prompts = []

        async def fake_embed(texts):
            return [[1.0] * 768 for _ in texts]

        async def fake_stream(model, system, prompt, thinking="low"):
            prompts.append(prompt)
            yield "Replace it [S1]."
            yield Usage(model, 1000, 100)

        monkeypatch.setattr(pipeline, "embed", fake_embed)
        monkeypatch.setattr(pipeline, "stream_text", fake_stream)

        async def work(conn: psycopg.AsyncConnection):
            events = [event async for event in run_pipeline(conn, question, role)]
            json.dumps(events)
            steps = {data["name"]: data["detail"] for name, data in events if name == "step"}
            return steps, prompts[0]

        return db(work, *before)

    return run


def hybrid(serial: str, question: str = "Which fuel return line must I inspect?") -> Ask:
    return Ask(question, "172R", serial, "hybrid")


def test_neighbours_get_different_notices(ask_hybrid):
    for serial, right, wrong in [
        ("17281572", "2012-02-02", "2013-03-15"),
        ("17281573", "2013-03-15", "2012-02-02"),
    ]:
        steps, prompt = ask_hybrid(hybrid(serial))
        assert right in steps["filter"]["allowed"] and wrong not in steps["filter"]["allowed"]
        assert f'document="{right}"' in prompt and wrong not in prompt


def test_gemini_reads_the_whole_paragraph_once(ask_hybrid):
    steps, prompt = ask_hybrid(hybrid("17280500", "Oil switch 83278?"), TWO_PIECES)
    assert prompt.count("Start of the rule. Replace the oil switch. The end.") == 1
    assert 'section="(g) Actions"' in prompt
    assert [f["document"] for f in steps["search"]["found"]].count("2013-11-11") == 1


def test_a_condition_reaches_gemini(ask_hybrid):
    rule = "UPDATE document_applicability SET only_if = 'If the kit is installed'"
    _, prompt = ask_hybrid(hybrid("17280500"), rule)
    assert 'condition="If the kit is installed"' in prompt


def test_hybrid_hides_a_manager_note(ask_hybrid):
    secret = "UPDATE documents SET access_level = 'manager' WHERE doc_code = '2013-11-11'"
    for role, visible in [("technician", False), ("manager", True)]:
        _, prompt = ask_hybrid(hybrid("17280500"), secret, role=role)
        assert ("2013-11-11" in prompt) is visible


def test_hybrid_stops_at_a_wrong_serial_form(ask_hybrid):
    with pytest.raises(ValueError, match="172R are written without letters"):
        ask_hybrid(hybrid("172R0500"))


def current(serial: str, question: str) -> Ask:
    return Ask(question, "172R", serial, "current")


def test_current_leaves_out_the_replaced_notice(ask_hybrid):
    question = "My oil switch is an 83278. Do I have to do anything?"
    steps, prompt = ask_hybrid(current("17280500", question))
    assert "2000-04-01" in steps["filter"]["replaced"]
    assert 'document="2013-11-11"' in prompt and "2000-04-01" not in prompt
    assert "newest" not in steps
    steps, prompt = ask_hybrid(hybrid("17280500", question))
    assert 'document="2000-04-01"' in prompt


def test_current_searches_for_the_new_number(ask_hybrid):
    steps, prompt = ask_hybrid(current("17280500", "What does 2000-04-01 say?"))
    assert "2013-11-11" in steps["embed"]["text"] and "2000-04-01" not in steps["embed"]["text"]
    assert "2000-04-01 was replaced by 2013-11-11." in prompt
    assert prompt.endswith("What does 2000-04-01 say?")  # Gemini sees the real question


def test_an_unknown_pipeline_gives_an_error():
    async def go():
        async for _ in run_pipeline(None, Ask("Why?", "172R", "17280500", "magic")):
            pass

    with pytest.raises(ValueError, match="There is no pipeline 'magic'"):
        asyncio.run(go())
