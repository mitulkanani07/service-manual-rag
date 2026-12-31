"""The full pipeline with a fake Gemini: refusal, second search, number check, time limit."""

import asyncio
from types import SimpleNamespace

import psycopg
import pytest
from psycopg.rows import dict_row

from app import gemini, pipeline, rerank, rewrite
from app.config import settings
from app.gemini import Usage
from app.pipeline import NOT_FOUND_TEXT, UNCONFIRMED_TEXT, Ask, run_pipeline
from app.rerank import Ranking, Score
from app.rewrite import SearchPlan


@pytest.fixture
def ask_full(db, monkeypatch):
    """points: the best points in the first and in the second round."""

    def run(answer: str, *points: int):
        rewrites, answers, left = [], [], list(points)

        async def fake_plan(model, system, prompt, schema, thinking="low"):
            rewrites.append(prompt)
            plan = SearchPlan(standalone_question="?", search_queries=["oil switch 83278"])
            return plan, Usage(model, 10, 1)

        async def fake_ranking(model, system, prompt, schema, thinking="low"):
            sections = prompt.split("<section ")[1:]
            place = next(n for n, s in enumerate(sections, 1) if "2013-11-11" in s)
            return Ranking(scores=[Score(section=place, score=left.pop(0))]), Usage(model)

        async def fake_embed(texts):
            return [[1.0] * 768 for _ in texts]

        async def fake_stream(model, system, prompt, thinking="low"):
            answers.append(prompt)
            yield answer
            yield Usage(model, 1000, 100)

        monkeypatch.setattr(rewrite, "generate_json", fake_plan)
        monkeypatch.setattr(rerank, "generate_json", fake_ranking)
        monkeypatch.setattr(pipeline, "embed", fake_embed)
        monkeypatch.setattr(pipeline, "stream_text", fake_stream)

        async def work(conn: psycopg.AsyncConnection):
            request = Ask("Must I replace my switch 83278?", "172R", "17280500", "full", top_k=1)
            async for _ in run_pipeline(conn, request):
                pass
            async with conn.cursor(row_factory=dict_row) as cur:
                await cur.execute("SELECT * FROM query_runs")
                return await cur.fetchone(), rewrites, answers

        return db(work)

    return run


def details(row: dict, name: str) -> list[dict]:
    return [s["detail"] for s in row["trace"]["steps"] if s["name"] == name]


def test_a_good_answer_passes_the_check(ask_full):
    # The date and the old number stand in the database, not in the text of the paragraph.
    answer = "Notice 2013-11-11 counts since August 1, 2013. It replaced 2000-04-01 [S1]."
    row, rewrites, _ = ask_full(answer, 3)
    assert (row["outcome"], row["answer"]) == ("answered", answer)
    assert details(row, "check") == [{"problems": []}]
    assert len(rewrites) == 1


def test_an_invented_number_replaces_the_answer(ask_full):
    row, _, _ = ask_full("Replace it every 4,500 flying hours [S1].", 3)
    assert (row["outcome"], row["answer"]) == ("not_found", UNCONFIRMED_TEXT)
    [check] = details(row, "check")
    assert check["problems"] == ["number 4500 is not in the cited sources"]
    assert "4,500" in check["draft"]
    assert [c["document"] for c in row["citations"]] == ["2013-11-11"]


def test_an_answer_without_a_source_still_offers_the_pages(ask_full):
    row, _, _ = ask_full("Yes, replace it.", 3)
    assert row["answer"] == UNCONFIRMED_TEXT
    assert [c["source"] for c in row["citations"]] == ["S1"]


def test_weak_paragraphs_give_a_second_search(ask_full):
    row, rewrites, answers = ask_full("Yes [S1].", 1, 2)
    assert row["outcome"] == "answered"
    assert "first search found only" not in rewrites[0]
    assert "first search found only" in rewrites[1]
    assert len(details(row, "rerank")) == 2 and len(answers) == 1


def test_two_weak_searches_refuse_without_the_answer_model(ask_full):
    row, rewrites, answers = ask_full("Never used [S1].", 1, 1)
    assert (row["outcome"], row["answer"]) == ("not_found", NOT_FOUND_TEXT)
    assert (len(rewrites), answers, row["citations"]) == (2, [], [])


def fake_client(monkeypatch, create):
    interactions = SimpleNamespace(create=create)
    client = SimpleNamespace(aio=SimpleNamespace(interactions=interactions))
    monkeypatch.setattr(gemini, "client", lambda: client)
    monkeypatch.setattr(settings, "gemini_timeout_seconds", 0.05)


async def read_all() -> str:
    parts = [p async for p in gemini.stream_text("gemini-3.8-flash", "", "")]
    return "".join(p for p in parts if isinstance(p, str))


def word(text: str) -> SimpleNamespace:
    return SimpleNamespace(event_type="step.delta", delta=SimpleNamespace(type="text", text=text))


def test_a_silent_gemini_gives_a_clear_error(monkeypatch):
    async def never(**_):
        await asyncio.sleep(60)

    fake_client(monkeypatch, never)
    with pytest.raises(TimeoutError, match="spending limit"):
        asyncio.run(read_all())
    with pytest.raises(TimeoutError, match="spending limit"):
        asyncio.run(gemini.generate_json("gemini-3.8-flash", "", "", SearchPlan))


def test_the_limit_counts_for_each_wait_not_for_the_whole_answer(monkeypatch):
    async def slow_but_alive(**_):
        async def events():
            for _ in range(4):
                await asyncio.sleep(0.03)  # together more than the limit
                yield word("a")

        return events()

    fake_client(monkeypatch, slow_but_alive)
    assert asyncio.run(read_all()) == "aaaa"


def test_a_stream_that_stops_in_the_middle_gives_an_error(monkeypatch):
    async def stops(**_):
        async def events():
            yield word("a")
            await asyncio.sleep(60)

        return events()

    fake_client(monkeypatch, stops)
    with pytest.raises(TimeoutError):
        asyncio.run(read_all())
