"""Rewriting the question, with a fake Gemini."""

import psycopg
import pytest
from psycopg.rows import dict_row

from app import pipeline, rewrite
from app.gemini import Usage
from app.pipeline import Ask, join_results, run_pipeline
from app.rewrite import SearchPlan, check_plan


def plan(question: str, *searches: str) -> SearchPlan:
    return SearchPlan(standalone_question=question, search_queries=list(searches))


def test_a_good_rewrite_is_kept():
    good = plan("What must I do if the wing strut has a crack?", "crack in wing strut")
    assert check_plan(good, "And if I find a crack?", ("How often must I inspect it?",)) == good


def test_a_lost_part_number_brings_back_the_typed_words():
    checked = check_plan(plan("?", "oil switch"), "Do I replace switch 83278?", ())
    assert checked.search_queries == ["Do I replace switch 83278?", "oil switch"]


def test_an_invented_part_number_is_thrown_away():
    checked = check_plan(plan("Is it 0500118-49?", "part 0500118-49"), "Which part?", ("The pipe",))
    assert checked.search_queries == ["The pipe Which part?"]
    assert checked.standalone_question == "The pipe Which part?"


def test_without_a_chat_the_typed_question_stays():
    checked = check_plan(plan("Another question?", "fuel return line"), "Is my fuel pipe ok?", ())
    assert checked.standalone_question == "Is my fuel pipe ok?"
    assert checked.search_queries == ["fuel return line"]


def test_at_most_three_searches():
    assert len(check_plan(plan("?", "a", " ", "b", "c", "d"), "?", ()).search_queries) == 3


def test_a_piece_found_twice_keeps_its_best_score():
    first = [{"id": 1, "rrf_score": 0.03}, {"id": 2, "rrf_score": 0.01}]
    second = [{"id": 2, "rrf_score": 0.02}]
    joined = join_results([first, second])
    assert [(c["id"], c["rrf_score"], c["from_search"]) for c in joined] == [
        (1, 0.03, 1),
        (2, 0.02, 2),
    ]


@pytest.fixture
def ask_rewrite(db, monkeypatch):
    def run(question: str, answer: SearchPlan, *history: str):
        prompts, embedded = [], []

        async def fake_json(model, system, prompt, schema, thinking="low"):
            prompts.append(prompt)
            return answer, Usage("gemini-3.5-flash-lite", 300, 50)

        async def fake_embed(texts):
            embedded.extend(texts)
            return [[1.0] * 768 for _ in texts]

        async def fake_stream(model, system, prompt, thinking="low"):
            prompts.append(prompt)
            yield "Replace it [S1]."
            yield Usage(model, 1000, 100)

        monkeypatch.setattr(rewrite, "generate_json", fake_json)
        monkeypatch.setattr(pipeline, "embed", fake_embed)
        monkeypatch.setattr(pipeline, "stream_text", fake_stream)

        async def work(conn: psycopg.AsyncConnection):
            request = Ask(question, "172R", "17280500", "rewrite", history=history)
            async for _ in run_pipeline(conn, request):
                pass
            async with conn.cursor(row_factory=dict_row) as cur:
                await cur.execute("SELECT * FROM query_runs")
                return prompts, embedded, await cur.fetchone()

        return db(work)

    return run


def test_the_rewrite_is_searched_but_the_typed_words_are_answered(ask_rewrite):
    full = "How long may I use the new oil switch?"
    prompts, embedded, row = ask_rewrite(
        "And how long may I use it?", plan(full, "oil switch", "hours limit"), "I have a new switch"
    )
    assert "- I have a new switch" in prompts[0] and prompts[0].endswith(
        "And how long may I use it?"
    )
    assert [text.rsplit(": ", 1)[1] for text in embedded] == ["oil switch", "hours limit"]
    # The typed question is asked. The earlier one stands apart, so it is not answered again.
    last, earlier = prompts[1].split("QUESTION\n")[1].split("\n\n", 1)
    assert last == "Cessna 172R, serial number 17280500: And how long may I use it?"
    assert earlier.startswith("EARLIER QUESTIONS") and earlier.endswith("- I have a new switch")
    assert full not in prompts[1]
    # Both calls are counted, each with the price of its own model.
    assert (row["input_tokens"], row["output_tokens"]) == (1300, 150)
    assert row["question"] == "And how long may I use it?"  # the history keeps the typed words
    names = [s["name"] for s in row["trace"]["steps"]]
    assert names == ["filter", "rewrite", "embed", "search", "answer"]


def test_another_airplane_stops_before_gemini(ask_rewrite):
    with pytest.raises(ValueError, match="You selected a 172R, but your question names a 172S"):
        ask_rewrite("And for my 172S?", plan("?", "?"))


def test_naming_the_selected_airplane_is_fine(ask_rewrite):
    prompts, _, _ = ask_rewrite("Is my 172R like a 172S?", plan("?", "172R 172S"))
    assert len(prompts) == 2
