"""The scoring must be right, or every number we publish is wrong. No Gemini needed."""

import asyncio
from collections import Counter

import psycopg
import pytest

from app import cache, pipeline
from app.config import settings
from app.gemini import Usage
from evals.run import ask_one
from evals.scoring import (
    Question,
    contains,
    load_questions,
    missing_values,
    proves,
    score_one,
    summary,
)

RAVI = next(q for q in load_questions() if q.id == "replaced-001")
NEW = {
    "doc_code": "2013-11-11",
    "text": "at intervals not to exceed 3,000 hours TIS on the P/N 83278 engine oil switch",
}
OLD = {"doc_code": "2000-04-01", "text": "P/N 83278 is installed: No further action is required"}


@pytest.mark.parametrize(
    ("text", "value", "expected"),
    [
        ("Replace it every 3,000 flying hours.", "3,000 hours", True),
        ("Replace it every 3000 hours TIS.", "3,000", True),
        ("within 12 calendar months", "12 months", True),
        ("a 100-hour limit, then 25 hours", "5 hours", False),
        ("The gap is 0.55 inch.", "0.5", False),
        ("The gap is **0.5** inch.", "0.5", True),
        ("part 0516031-12", "0516031-1", False),
        ("notice 2013–03–15", "2013-03-15", True),
        ("P/N 0500118-49.", "0500118-49", True),
        ("If so, install the reinforcement service kit.", "install ... service kit", True),
        ("With no service kit installed, inspect it.", "install ... service kit", False),
    ],
)
def test_values_are_compared_exactly(text, value, expected):
    assert contains(text, value) is expected


def test_right_answer_gets_every_point():
    score = score_one(RAVI, "answered", "Replace it every 3,000 hours [S1].", [OLD, NEW], [NEW])
    assert score["correct"] and score["source_found"] and score["source_cited"]
    assert score["rank"] == 2


def test_old_rule_is_wrong_and_shows_that_search_failed():
    score = score_one(RAVI, "answered", "No further action is required [S1].", [OLD], [OLD])
    assert not score["correct"] and not score["source_found"] and score["rank"] is None
    assert (score["missing"], score["unwanted"]) == (["3,000"], ["no further action"])


def test_refusing_is_right_only_when_there_is_no_answer():
    tire = next(q for q in load_questions() if q.id == "not-found-002")
    assert score_one(tire, "not_found", "I found no answer", [], [])["correct"]
    assert not score_one(tire, "answered", "42 psi", [], [])["correct"]
    safe = next(q for q in load_questions() if q.id == "not-found-001")
    assert score_one(safe, "answered", "I cannot say whether it is safe.", [], [])["correct"]
    assert not score_one(safe, "answered", "Yes, it is safe.", [], [])["correct"]
    assert score_one(RAVI, "not_found", "I found no answer", [NEW], [])["wrong_refusal"]


def test_two_part_question_needs_both_places():
    both = next(q for q in load_questions() if q.id == "two-part-001")
    half = {"doc_code": "2011-10-09", "text": "every 100 hours TIS or every 12 months"}
    assert not score_one(both, "answered", "", [half], [])["source_found"]


def test_summary_counts_a_crash_as_wrong():
    good = score_one(RAVI, "answered", "3,000", [NEW], [NEW])
    row = {"type": "replaced", "expect": "answer", "from_cache": False}
    total = summary([row | {"score": good}, row | {"score": {"correct": False}, "error": "x"}])
    assert total["correct"] == {"yes": 1, "of": 2, "percent": 50}
    assert (total["rank_quality_mrr"], total["crashed"]) == (0.5, 1)


def test_question_file_has_the_planned_numbers():
    questions = load_questions()
    assert Counter(q.split for q in questions) == {"dev": 40, "test": 20}
    assert len({q.id for q in questions}) == 60
    kinds = {q.type for q in questions}
    for split in ("dev", "test"):
        assert {q.type for q in load_questions(split)} == kinds
    for q in questions:
        assert bool(q.sources) == bool(q.must_include) == (q.expect == "answer"), q.id


def test_every_expected_value_is_in_the_documents():
    """Runs only when the documents are loaded. Changes nothing."""
    try:
        with psycopg.connect(settings.database_url) as conn:
            texts = {
                (code, place): text
                for code, place, text in conn.execute(
                    """SELECT doc_code, section_ref, content
                       FROM sections s JOIN documents d ON d.id = s.document_id
                       UNION ALL
                       SELECT doc_code, split_part(label, '.', 1), ai_text
                       FROM figures f JOIN documents d ON d.id = f.document_id"""
                )
            }
    except psycopg.OperationalError:
        pytest.skip("no database")
    if not texts:
        pytest.skip("no documents are loaded")
    for q in load_questions():
        known = ""
        for source in q.sources:
            text = texts[source.doc_code, source.section]
            assert proves(source, source.doc_code, text), (q.id, source.text)
            known += f" {source.doc_code} {text}"
        if q.sources:
            assert not missing_values(known, q), q.id


def test_cache_saves_one_file_for_each_different_request(tmp_path, monkeypatch):
    monkeypatch.setattr(cache, "CACHE_DIR", tmp_path / "cache")
    cache.save({"prompt": "a"}, {"text": "1"})
    assert not cache.CACHE_DIR.exists()  # off by default

    monkeypatch.setattr(cache, "mode", "on")
    cache.save({"prompt": "a"}, {"text": "1"})
    assert cache.load({"prompt": "a"}) == {"text": "1"}
    assert cache.load({"prompt": "b"}) is None

    monkeypatch.setattr(cache, "mode", "fresh")
    assert cache.load({"prompt": "a"}) is None


def test_saved_answer_is_the_same_and_asks_gemini_only_once(tmp_path, monkeypatch):
    from types import SimpleNamespace as Fake

    from app import gemini

    calls = []

    async def create(**kwargs):
        calls.append(kwargs)

        async def events():
            first = Fake(type="model_output", content=[Fake(type="text", text="Replace it. ")])
            yield Fake(event_type="step.start", step=first)
            for text in ("Every 3,000 ", "hours [S1]."):
                yield Fake(event_type="step.delta", delta=Fake(type="text", text=text))
            usage = Fake(total_input_tokens=10, total_output_tokens=3, total_thought_tokens=2)
            yield Fake(event_type="interaction.completed", interaction=Fake(usage=usage))

        return events()

    fake = Fake(aio=Fake(interactions=Fake(create=create)))
    monkeypatch.setattr(gemini, "client", lambda: fake)
    monkeypatch.setattr(cache, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(cache, "mode", "on")

    async def ask():
        parts = [p async for p in gemini.stream_text("m", "system", "prompt")]
        return "".join(parts[:-1]), parts[-1]

    first, second = asyncio.run(ask()), asyncio.run(ask())
    assert first == second == ("Replace it. Every 3,000 hours [S1].", gemini.Usage("m", 10, 5))
    assert len(calls) == 1


def test_the_judge_sees_the_condition_too(monkeypatch):
    from evals import judge as judging

    prompts = []

    async def fake_json(model, system, prompt, schema):
        prompts.append(prompt)
        return schema(claims=[]), Usage(model, 1, 1)

    monkeypatch.setattr(judging, "generate_json", fake_json)
    piece = NEW | {"source": "S1", "effective_on": "2013-08-01"}
    for condition in ("If the kit is installed", None):
        asyncio.run(judging.judge("?", "Yes [S1]", [piece | {"condition": condition}]))
    assert "Condition: If the kit is installed" in prompts[0]
    assert "Condition" not in prompts[1]


def test_a_typing_mistake_in_a_question_gives_an_error():
    with pytest.raises(ValueError):
        Question(**RAVI.model_dump(), must_inclde=["x"])


def test_one_question_goes_through_the_whole_runner(db, monkeypatch):
    async def fake_embed(texts):
        return [[1.0] * 768 for _ in texts]

    async def fake_stream(model, system, prompt, thinking="low"):
        assert "What must I do? And how long may I use it?" in prompt  # the earlier question
        yield "Replace it every 3,000 hours [S1]."
        yield Usage(model, 1000, 100)

    monkeypatch.setattr(pipeline, "embed", fake_embed)
    monkeypatch.setattr(pipeline, "stream_text", fake_stream)
    question = RAVI.model_copy(
        update={"history": ["What must I do?"], "question": "And how long may I use it?"}
    )
    result = db(
        lambda conn: ask_one(conn, question, "basic"), "UPDATE chunks SET pipeline = 'basic'"
    )
    assert (result["outcome"], result["score"]["correct"]) == ("answered", True)
    assert not result["score"]["source_found"]  # the test pieces hold only a title
    assert len(result["found"]) == 5
    assert result["cited"][0].startswith("S1 = ")
    assert result["cost_usd"] > 0
