"""Reranking, with a fake Gemini."""

import asyncio

import psycopg
import pytest
from psycopg.rows import dict_row
from pydantic import ValidationError

from app import pipeline, rerank, rewrite
from app.gemini import Usage
from app.pipeline import Ask, run_pipeline
from app.rerank import MAX_CHARS, Ranking, Score, format_sections, sort_by_points
from app.rewrite import SearchPlan


def ranking(**points: int) -> Ranking:
    return Ranking(scores=[Score(section=int(n[1:]), score=p) for n, p in points.items()])


def section(name: str, *matched: str) -> dict:
    return {"doc_code": "2013-11-11", "section": name, "matched": list(matched) or ["text"]}


def test_most_points_first_and_equal_points_keep_the_search_order():
    done = sort_by_points([section(n) for n in "abcd"], ranking(s1=1, s2=3, s3=1, s4=3))
    assert [(s["section"], s["points"], s["place_before"]) for s in done] == [
        ("b", 3, 2),
        ("d", 3, 4),
        ("a", 1, 1),
        ("c", 1, 3),
    ]


def test_a_forgotten_section_gets_zero_and_an_unknown_one_is_ignored():
    done = sort_by_points([section("a"), section("b")], ranking(s2=1, s9=3))
    assert [(s["section"], s["points"]) for s in done] == [("b", 1), ("a", 0)]


def test_points_outside_0_to_3_are_refused():
    with pytest.raises(ValidationError):
        Score(section=1, score=4)


def test_gemini_reads_the_matched_pieces_but_not_too_much():
    text = format_sections(
        [section('The "rule"', "first piece", "second piece"), section("b", "x" * 9999)]
    )
    assert "first piece ... second piece" in text
    assert "heading=\"The 'rule'\"" in text
    assert text.count("x") == MAX_CHARS


def test_an_empty_list_needs_no_gemini():
    assert asyncio.run(rerank.rerank("?", []))[0] == []


def test_the_best_paragraph_reaches_the_answer(db, monkeypatch):
    prompts = []

    async def fake_plan(model, system, prompt, schema, thinking="low"):
        return SearchPlan(standalone_question="?", search_queries=["oil"]), Usage(model, 10, 1)

    async def fake_ranking(model, system, prompt, schema, thinking="low"):
        prompts.append(prompt)
        last = prompt.count("<section ")
        return Ranking(scores=[Score(section=last, score=3)]), Usage(model, 100, 10)

    async def fake_embed(texts):
        return [[1.0] * 768 for _ in texts]

    async def fake_stream(model, system, prompt, thinking="low"):
        prompts.append(prompt)
        yield "Yes [S1]."
        yield Usage(model, 1000, 100)

    monkeypatch.setattr(rewrite, "generate_json", fake_plan)
    monkeypatch.setattr(rerank, "generate_json", fake_ranking)
    monkeypatch.setattr(pipeline, "embed", fake_embed)
    monkeypatch.setattr(pipeline, "stream_text", fake_stream)

    async def work(conn: psycopg.AsyncConnection):
        request = Ask("And the oil switch?", "172R", "17280500", "rerank", top_k=1)
        async for _ in run_pipeline(conn, request):
            pass
        async with conn.cursor(row_factory=dict_row) as cur:
            await cur.execute("SELECT * FROM query_runs")
            return await cur.fetchone()

    row = db(work)
    steps = {s["name"]: s["detail"] for s in row["trace"]["steps"]}
    short_list, kept = steps["search"]["found"], steps["rerank"]["found"]
    assert len(short_list) > 1  # more than top_k
    assert [k["document"] for k in kept] == [short_list[-1]["document"]]
    assert (kept[0]["points"], kept[0]["place_before"]) == (3, len(short_list))
    assert "And the oil switch?" in prompts[0]  # the typed words, not the rewrite
    assert prompts[1].count("<source ") == 1
    assert f'document="{kept[0]["document"]}"' in prompts[1]
    assert (row["input_tokens"], row["output_tokens"]) == (1110, 111)  # all three calls
