"""Demo mode: the files in seed/ and the saved answers, without an API key."""

import asyncio
import hashlib
import json

import psycopg
import pytest
from fastapi.testclient import TestClient
from test_api import MANAGER, events_of

from app import demo, documents, gemini, seed
from app.config import settings
from app.main import app

BACKEND = seed.BACKEND
OIL = {"question": demo.OIL, "model": "172R", "serial": "17280500"}
PRICE = OIL | {"question": demo.QUESTIONS[-1].question}


def work_on(url: str, work):
    async def go():
        async with await psycopg.AsyncConnection.connect(url, autocommit=True) as conn:
            return await work(conn)

    return asyncio.run(go())


@pytest.fixture(scope="module")
def seeded(tmp_path_factory) -> str:
    """A new database, filled only with the files from seed/."""
    with psycopg.connect(settings.database_url, autocommit=True) as admin:
        admin.execute("DROP DATABASE IF EXISTS rag_test_seed WITH (FORCE)")
        admin.execute("CREATE DATABASE rag_test_seed")
    url = settings.database_url.rsplit("/", 1)[0] + "/rag_test_seed"
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute((BACKEND / "db" / "schema.sql").read_text())
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(seed, "FIGURE_DIR", tmp_path_factory.mktemp("figures"))
        assert work_on(url, seed.compare_with_seed) == "empty"
        work_on(url, seed.load_seed)
        names = [path.name for path in seed.FIGURE_DIR.iterdir()]
    assert sorted(names) == sorted(
        row["image_path"].rsplit("/", 1)[1] for row in seed.read_table("figures")
    )
    return url


@pytest.fixture
def api(seeded, monkeypatch):
    """The app in demo mode. Any try to reach Gemini stops the test."""

    def no_gemini():
        raise AssertionError("Demo mode asked Gemini")

    async def no_pause(_):
        pass

    monkeypatch.setattr(settings, "database_url", seeded)
    monkeypatch.setattr(settings, "demo_mode", True)
    monkeypatch.setattr(settings, "gemini_api_key", "")
    monkeypatch.setattr(gemini, "client", no_gemini)
    monkeypatch.setattr(demo.asyncio, "sleep", no_pause)
    with TestClient(app) as client:
        yield client


# ---------- The files ----------


def test_the_seed_belongs_to_the_sample_files():
    loaded = seed.read_table("documents")
    assert len(loaded) == 17
    for document in loaded:
        data = (BACKEND / document["file_path"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == document["sha256"], document["doc_code"]


def test_every_question_has_both_answers_and_real_sources():
    known = {int(d["id"]): d for d in seed.read_table("documents")}
    chunks = {int(c["id"]): int(c["document_id"]) for c in seed.read_table("chunks")}
    saved = demo.saved_answers()
    assert [(a["question"], a["pipeline"]) for a in saved] == [
        (q.question, pipeline) for q in demo.QUESTIONS for pipeline in demo.PIPELINES
    ]
    assert len(demo.QUESTIONS) == 12
    for answer in saved:
        *_, last = answer["events"]
        assert last["name"] == "done" and "run_id" not in last["data"]
        for source in last["data"]["citations"]:
            document = known[source["document_id"]]
            assert source["document"] == document["doc_code"]
            assert chunks[source["chunk_id"]] == source["document_id"]
            assert source["page"] <= int(document["page_count"])


def test_export_and_load_change_nothing(seeded, monkeypatch, tmp_path):
    monkeypatch.setattr(seed, "SEED", tmp_path)
    monkeypatch.setattr(seed.shutil, "copyfile", lambda *_: None)
    work_on(seeded, seed.export_seed)
    for table in seed.TABLES:
        again = (tmp_path / f"{table}.csv.gz").read_bytes()
        assert again == (BACKEND / "seed" / f"{table}.csv.gz").read_bytes(), table


def test_a_private_upload_is_never_exported(db):
    async def work(conn):
        with pytest.raises(ValueError, match="SECRET"):
            await seed.export_seed(conn)

    db(
        work,
        "UPDATE documents SET file_path = 'sample/pdfs/x.pdf'",
        """INSERT INTO documents (doc_code, title, doc_type, published_on, effective_on,
               file_path, sha256, page_count, ingest_status)
           VALUES ('SECRET', '', 'policy', now(), now(), 'uploads/a.pdf', '', 1, 'ready')""",
    )


# ---------- The database ----------


def test_a_new_document_gets_a_free_id(seeded):
    async def work(conn):
        assert await seed.compare_with_seed(conn) == "same"
        row = await conn.execute(
            """INSERT INTO documents (doc_code, title, doc_type, published_on, effective_on,
                   file_path, sha256, page_count)
               VALUES ('NEW', '', 'policy', now(), now(), '', '', 1) RETURNING id"""
        )
        [number] = await row.fetchone()
        assert await seed.compare_with_seed(conn) == "other"
        await conn.execute("DELETE FROM documents WHERE id = %s", (number,))
        return number

    assert work_on(seeded, work) > max(int(d["id"]) for d in seed.read_table("documents"))


def test_demo_mode_does_not_start_with_other_documents(test_db, monkeypatch):
    monkeypatch.setattr(settings, "database_url", test_db)
    monkeypatch.setattr(settings, "demo_mode", True)
    with pytest.raises(RuntimeError, match="load-seed"), TestClient(app):
        pass


# ---------- The API in demo mode ----------


def test_a_saved_answer_is_played_again(api):
    events = events_of(api.post("/api/ask", json=OIL))
    names = [name for name, _ in events]
    assert names.count("token") > 1 and {"step", "token", "done"} == set(names)
    done = events[-1][1]
    assert "3,000 flying hours" in done["answer"]
    assert (
        "".join(data["text"] for name, data in events if name == "token").strip()
        == (done["answer"])
    )

    run = api.get(f"/api/runs/{done['run_id']}").json()
    assert run["answer"] == done["answer"] and run["trace"]["replay"]
    assert run["trace"]["steps"] == [data for name, data in events if name == "step"]
    url = f"/api/runs/{done['run_id']}/feedback"
    assert api.post(url, json={"value": 1}).status_code == 204
    again = events_of(api.post("/api/ask", json=OIL))[-1][1]
    assert again["run_id"] != done["run_id"]  # one visitor never changes the run of another


def test_visitors_do_not_wait_for_each_other(api, monkeypatch):
    """A replay must not keep a database connection during its pauses."""

    def taken():
        return app.state.pool.get_stats().get("requests_num", 0)

    during = []

    async def look(_):
        during.append(taken())

    monkeypatch.setattr(demo.asyncio, "sleep", look)
    before = taken()
    assert events_of(api.post("/api/ask", json=OIL))[-1][0] == "done"
    assert set(during) == {before} and taken() == before + 1


def test_basic_rag_shows_its_real_mistake(api):
    done = events_of(api.post("/api/ask", json=OIL | {"pipeline": "basic"}))[-1][1]
    assert "no further action" in done["answer"]
    assert "2000-04-01" in {source["document"] for source in done["citations"]}


def test_every_offered_question_works(api):
    offered = api.get("/api/demo", headers=MANAGER).json()
    assert offered["demo"] and len(offered["questions"]) == 12
    for q in offered["questions"]:
        history = [{"role": "user", "text": q["after"]}] if q["after"] else []
        body = {name: q[name] for name in ("question", "model", "serial")} | {"history": history}
        for pipeline in demo.PIPELINES:
            answer = api.post("/api/ask", json=body | {"pipeline": pipeline}, headers=MANAGER)
            name, done = events_of(answer)[-1]
            assert name == "done", q
            for source in done["citations"]:
                pdf = api.get(f"/api/documents/{source['document_id']}/file", headers=MANAGER)
                assert pdf.content.startswith(b"%PDF")


@pytest.mark.parametrize(
    "change",
    [
        {"question": "Is my airplane safe to fly?"},
        {"serial": "17281450"},  # the saved answer belongs to another airplane
        {"question": "What if I do not know how many hours it has?"},  # without its first question
        {"question": PRICE["question"]},  # a technician may not see the prices
        {"pipeline": "hybrid"},
    ],
)
def test_other_questions_need_a_key(api, change):
    events = events_of(api.post("/api/ask", json=OIL | change))
    assert events == [("error", {"message": "Add a Gemini API key to ask your own questions."})]


def test_the_manager_answer_stays_private(api):
    questions = api.get("/api/demo").json()["questions"]
    assert len(questions) == 11 and "$" not in json.dumps(questions)
    done = events_of(api.post("/api/ask", json=PRICE, headers=MANAGER))[-1][1]
    assert "$136" in done["answer"]
    assert api.get(f"/api/runs/{done['run_id']}").status_code == 404


def test_documents_cannot_be_changed(api, monkeypatch, tmp_path):
    monkeypatch.setattr(documents, "UPLOADS", tmp_path)
    number = api.get("/api/documents").json()[0]["id"]
    file = {"file": ("a.pdf", b"%PDF")}
    answers = [
        api.post("/api/documents", files=file, headers=MANAGER),
        api.delete(f"/api/documents/{number}", headers=MANAGER),
    ]
    assert [a.status_code for a in answers] == [403, 403]
    assert answers[0].json()["detail"] == demo.READ_ONLY
    assert not list(tmp_path.iterdir())


def test_without_demo_mode_nothing_is_replayed(api, monkeypatch):
    monkeypatch.setattr(settings, "demo_mode", False)
    assert api.get("/api/demo").json() == {"demo": False, "questions": []}
