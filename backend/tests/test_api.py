"""The web API with its own copy of the test database and a fake Gemini."""

import json

import psycopg
import pytest
from fastapi.testclient import TestClient

from app import documents, main, pipeline
from app.config import settings
from app.gemini import Usage
from app.ingest import Result
from app.main import GENERAL_ERROR, TOO_SLOW, app

MANAGER = {"X-Demo-Role": "manager"}
OIL = {"question": "Must I replace my switch 83278?", "model": "172R", "serial": "17280500"}
PRICES = "'SHOP-PRICES', 'Prices', 'policy', '2013-01-01', '2013-01-01', 'manager'"


@pytest.fixture
def api(test_db, monkeypatch, tmp_path):
    name = "rag_test_api"
    with psycopg.connect(settings.database_url, autocommit=True) as admin:
        admin.execute(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
        admin.execute(f"CREATE DATABASE {name} TEMPLATE rag_test")
    url = test_db.rsplit("/", 1)[0] + f"/{name}"
    monkeypatch.setattr(settings, "database_url", url)
    monkeypatch.setattr(documents, "BACKEND", tmp_path)
    monkeypatch.setattr(documents, "UPLOADS", tmp_path / "uploads")
    (tmp_path / "uploads").mkdir()
    with psycopg.connect(url, autocommit=True) as conn, TestClient(app) as client:
        client.db = conn
        yield client


@pytest.fixture
def fake_gemini(monkeypatch):
    async def fake_embed(texts):
        return [[1.0] * 768 for _ in texts]

    async def fake_stream(model, system, prompt, thinking="low"):
        for part in ("Yes, replace", " the switch ", "[S1]."):
            yield part
        yield Usage(model, 1000, 100)

    monkeypatch.setattr(pipeline, "embed", fake_embed)
    monkeypatch.setattr(pipeline, "stream_text", fake_stream)


def events_of(response) -> list[tuple[str, dict]]:
    assert response.status_code == 200
    events = []
    for message in response.text.strip().split("\n\n"):
        name, data = message.split("\n")
        events.append((name.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return events


def id_of(api, code: str) -> int:
    return api.db.execute("SELECT id FROM documents WHERE doc_code = %s", (code,)).fetchone()[0]


def add_private_document(api, path: str = "prices.pdf") -> int:
    [number] = api.db.execute(
        f"""INSERT INTO documents (doc_code, title, doc_type, published_on, effective_on,
                access_level, file_path, sha256, page_count, ingest_status)
            VALUES ({PRICES}, '{path}', 'x', 1, 'ready') RETURNING id"""
    ).fetchone()
    return number


# ---------- Questions ----------


def test_an_answer_arrives_in_parts_and_is_saved(api, fake_gemini):
    events = events_of(api.post("/api/ask", json=OIL | {"pipeline": "hybrid"}))
    names = [name for name, _ in events]
    assert names[0] == "step" and names[-1] == "done"
    text = "".join(data["text"] for name, data in events if name == "token")
    done = events[-1][1]
    assert text == done["answer"] == "Yes, replace the switch [S1]."

    run = api.get(f"/api/runs/{done['run_id']}").json()
    assert (run["question"], run["answer"]) == (OIL["question"], text)
    url = f"/api/runs/{done['run_id']}/feedback"
    assert api.post(url, json={"value": -1}).status_code == 204
    assert api.post(url, json={"value": 5}).status_code == 422
    assert api.get(f"/api/runs/{done['run_id']}").json()["feedback"] == -1


def test_a_wrong_serial_gives_a_helpful_event(api, fake_gemini):
    question = OIL | {"serial": "172S9500", "pipeline": "hybrid"}
    [(name, data)] = events_of(api.post("/api/ask", json=question))
    assert name == "error" and "are written without letters" in data["message"]


@pytest.mark.parametrize(
    ("error", "message"),
    [(RuntimeError, GENERAL_ERROR), (ValueError, GENERAL_ERROR), (TimeoutError, TOO_SLOW)],
)
def test_a_crash_does_not_show_its_details(api, monkeypatch, error, message):
    async def broken(*_):
        yield "token", {"text": "Yes"}
        raise error("secret details")

    monkeypatch.setattr(main, "run_pipeline", broken)
    events = events_of(api.post("/api/ask", json=OIL))
    assert events == [("token", {"text": "Yes"}), ("error", {"message": message})]


@pytest.mark.parametrize(
    ("change", "status"),
    [
        ({"model": " fra150l "}, 200),
        ({"model": "210-5A"}, 200),
        ({"model": "T337H-SP"}, 200),
        ({"model": "Boeing 747"}, 422),
        ({"serial": "1728 0500"}, 422),
        ({"question": "   "}, 422),
        ({"question": "a" * 501}, 422),
        ({"pipeline": "magic"}, 422),
    ],
)
def test_the_request_is_checked(api, monkeypatch, change, status):
    async def nothing(*_):
        yield "done", {}

    monkeypatch.setattr(main, "run_pipeline", nothing)
    assert api.post("/api/ask", json=OIL | change).status_code == status


def test_only_the_questions_of_the_history_are_used(api, monkeypatch):
    seen = []

    async def remember(conn, question, role):
        seen.append((question.history, role))
        yield "done", {}

    monkeypatch.setattr(main, "run_pipeline", remember)
    history = [{"role": "user", "text": "First?"}, {"role": "assistant", "text": "Yes."}]
    api.post("/api/ask", json=OIL | {"history": history}, headers=MANAGER)
    assert seen == [(("First?",), "manager")]


# ---------- Roles ----------


@pytest.mark.parametrize("name", ["basic", "hybrid"])
def test_a_technician_never_finds_private_text(api, fake_gemini, name):
    document = add_private_document(api)
    api.db.execute(
        """INSERT INTO document_applicability (document_id) VALUES (%s)""",
        (document,),
    )
    api.db.execute(
        """INSERT INTO chunks (document_id, pipeline, chunk_index, content, page, content_hash,
               embed_model, embedding)
           SELECT %s, p, 0, 'One hour costs $118', 1, '', 'test', %s::vector
           FROM unnest(ARRAY['basic', 'full']) p""",
        (document, json.dumps([1.0] * 768)),
    )
    question = OIL | {"question": "What does one hour cost?", "pipeline": name}
    technician = api.post("/api/ask", json=question)
    assert "SHOP-PRICES" not in technician.text
    manager = api.post("/api/ask", json=question, headers=MANAGER)
    assert "SHOP-PRICES" in manager.text

    run_id = events_of(manager)[-1][1]["run_id"]
    assert api.get(f"/api/runs/{run_id}").status_code == 404
    assert api.get(f"/api/runs/{run_id}", headers=MANAGER).status_code == 200


def test_a_private_file_does_not_seem_to_exist(api, tmp_path):
    (tmp_path / "prices.pdf").write_bytes(b"%PDF")
    document = add_private_document(api)
    [figure] = api.db.execute(
        """INSERT INTO figures (document_id, kind, label, page, bbox, image_path, ai_text)
           VALUES (%s, 'table', '', 1, '{0,0,1,1}', 'prices.pdf', '') RETURNING id""",
        (document,),
    ).fetchone()
    for url in (f"/api/documents/{document}/file", f"/api/figures/{figure}/image"):
        assert api.get(url).status_code == 404
        assert api.get(url, headers=MANAGER).content == b"%PDF"

    def codes(headers=None):
        return [d["doc_code"] for d in api.get("/api/documents", headers=headers).json()]

    assert "SHOP-PRICES" not in codes() and "SHOP-PRICES" in codes(MANAGER)


def test_only_a_manager_can_change_documents(api):
    decision = {"json": {"decision": "approve"}}
    for method, url, extra in [
        ("POST", "/api/documents", {"files": {"file": b"%PDF"}}),
        ("PATCH", "/api/documents/1", decision),
        ("DELETE", "/api/documents/1", {}),
        ("GET", "/api/supersessions", {}),
        ("PATCH", "/api/supersessions/1", decision),
    ]:
        assert api.request(method, url, **extra).status_code == 403
    assert api.get("/api/documents", headers={"X-Demo-Role": "boss"}).status_code == 422


# ---------- Airplanes and notices ----------


def test_the_notices_of_ravis_airplane(api):
    answer = api.get("/api/airplanes/172r/17280500/notices").json()
    always = {n["doc_code"] for n in answer["notices"] if not n["only_if"]}
    assert always == {"2001-06-17", "2013-11-11"}
    assert "not complete" in answer["note"]

    wrong = api.get("/api/airplanes/172R/172S9500/notices")
    assert wrong.status_code == 422 and "without letters" in wrong.json()["detail"]


def test_a_mistyped_serial_number_gets_a_hint(api):
    """The number may also belong to a newer airplane, so it is a hint and not an error."""

    def hint(model, serial):
        return api.get(f"/api/airplanes/{model}/{serial}/notices").json()["hint"]

    assert hint("172R", "17280500") is None
    assert "17280001 to 17281618" in hint("172R", "99999999")
    assert "172S8001 to 172S" in hint("172S", "172S1")
    assert "names a 999X" in hint("999X", "123")


def test_the_page_place_of_a_rule_and_of_an_answer(api, fake_gemini):
    """A paragraph is stored in pieces. The reader must see all of them marked."""
    document = id_of(api, "2013-11-11")
    api.db.execute(
        "UPDATE documents SET card = %s WHERE id = %s",
        (json.dumps({"danger": "", "actions": [{"section_ref": "(g)(1)"}]}), document),
    )
    [section] = api.db.execute(
        """INSERT INTO sections (document_id, section_ref, heading, content, page_from, page_to)
           VALUES (%s, '(g)', 'Actions', 'Replace switch 83278.', 1, 2) RETURNING id""",
        (document,),
    ).fetchone()
    api.db.execute(
        "UPDATE chunks SET section_id = %s, bbox = '{1,2,3,4}' WHERE document_id = %s",
        (section, document),
    )
    api.db.execute(
        """INSERT INTO chunks (document_id, section_id, pipeline, chunk_index, content, page, bbox,
               content_hash, embed_model, embedding)
           SELECT document_id, section_id, 'full', 1, 'more', 2, '{5,6,7,8}', '', 'test', embedding
           FROM chunks WHERE document_id = %s""",
        (document,),
    )
    both = [{"page": 1, "bbox": [1, 2, 3, 4]}, {"page": 2, "bbox": [5, 6, 7, 8]}]

    notices = api.get("/api/airplanes/172R/17280500/notices").json()["notices"]
    places = {n["doc_code"]: n["rule_boxes"] for n in notices}
    assert places["2013-11-11"] == both and places["2001-06-17"] is None

    found = events_of(api.post("/api/ask", json=OIL | {"pipeline": "current"}))[-1][1]
    [citation] = [c for c in found["citations"] if c["document"] == "2013-11-11"]
    assert citation["boxes"] == both


def test_the_list_names_the_newer_notice(api):
    replaced = {d["doc_code"]: d["replaced_by"] for d in api.get("/api/documents").json()}
    assert replaced["2000-04-01"] == "2013-11-11" and replaced["2013-11-11"] is None


def test_old_and_new_notice_side_by_side(api):
    both = api.get("/api/notices/2013-11-11/changes").json()
    assert both["new"]["effective_on"] == "2013-08-01"
    assert [old["doc_code"] for old in both["old"]] == ["2000-04-01"]
    assert both["old"][0]["id"] == id_of(api, "2000-04-01")
    # 80-04-08 is not one of our PDFs.
    [old] = api.get("/api/notices/2001-23-03/changes").json()["old"]
    assert (old["doc_code"], old["id"]) == ("80-04-08", None)
    assert api.get("/api/notices/1999-01-01/changes").status_code == 404


# ---------- Manager work ----------


def test_an_upload_waits_for_a_person(api, monkeypatch, tmp_path):
    saved = []

    async def fake_ingest(conn, path, access_level):
        saved.append((path.read_bytes(), access_level))
        document = add_private_document(api, f"uploads/{path.name}")
        conn_sql = "UPDATE documents SET ingest_status = 'needs_review' WHERE id = %s"
        await conn.execute(conn_sql, (document,))
        return Result("SHOP-PRICES", problems=["look here"])

    monkeypatch.setattr(documents, "ingest_file", fake_ingest)
    answer = api.post(
        "/api/documents",
        files={"file": ("../../evil.pdf", b"%PDF new")},
        data={"access_level": "manager"},
        headers=MANAGER,
    )
    assert answer.status_code == 201 and answer.json()["problems"] == ["look here"]
    assert saved == [(b"%PDF new", "manager")]
    [file] = (tmp_path / "uploads").iterdir()

    url = f"/api/documents/{id_of(api, 'SHOP-PRICES')}"
    approve = {"json": {"decision": "approve"}, "headers": MANAGER}
    assert api.patch(url, **approve).json() == {"ingest_status": "ready"}
    assert api.patch(url, **approve).status_code == 409  # already decided
    assert api.delete(url, headers=MANAGER).status_code == 204
    assert not file.exists()
    assert api.delete(url, headers=MANAGER).status_code == 404


@pytest.mark.parametrize("data", [b"hello", b"%PDF-1.7 broken"])
def test_a_wrong_file_is_refused_and_not_kept(api, tmp_path, data):
    answer = api.post("/api/documents", files={"file": data}, headers=MANAGER)
    assert answer.status_code == 422 and "PDF" in answer.json()["detail"]
    assert list((tmp_path / "uploads").iterdir()) == []


def test_a_sample_file_is_never_deleted(api, tmp_path):
    (tmp_path / "prices.pdf").write_bytes(b"%PDF")
    document = add_private_document(api)
    assert api.delete(f"/api/documents/{document}", headers=MANAGER).status_code == 204
    assert (tmp_path / "prices.pdf").exists()


def test_deleting_a_new_notice_cannot_bring_the_old_one_back(api):
    new, old = (f"/api/documents/{id_of(api, c)}" for c in ("2013-11-11", "2000-04-01"))
    refused = api.delete(new, headers=MANAGER)
    assert refused.status_code == 409
    assert refused.json()["detail"] == "This notice replaced 2000-04-01. Delete 2000-04-01 first."
    assert api.delete(old, headers=MANAGER).status_code == 204
    assert api.delete(new, headers=MANAGER).status_code == 204


def test_a_link_is_approved_only_with_proof(api):
    sql = "UPDATE supersessions SET review_status = 'suggested' WHERE old_doc_code = '2000-04-01'"
    api.db.execute(sql)
    [link] = api.get("/api/supersessions", headers=MANAGER).json()
    url = f"/api/supersessions/{link['id']}"
    refused = api.patch(url, json={"decision": "approve"}, headers=MANAGER)
    assert refused.status_code == 409 and "does not say" in refused.json()["detail"]
    rejected = api.patch(url, json={"decision": "reject"}, headers=MANAGER)
    assert rejected.json() == {"review_status": "rejected"}
    assert api.get("/api/supersessions", headers=MANAGER).json() == []


def test_scores_and_health(api):
    results = api.get("/api/evals").json()
    assert {r["pipeline"] for r in results} >= {"basic", "full"}
    assert len(results) == len({(r["pipeline"], r["split"]) for r in results})
    assert api.get("/api/health").json() == {"database": "ok"}


def test_the_newest_result_counts_not_the_last_file_name(api, tmp_path, monkeypatch):
    for name, date in (
        ("2027-01-02", "2027-01-02T09:00:00"),
        ("2027-01-02-1830", "2027-01-02T18:30:00"),
    ):
        result = {"pipeline": "full", "split": "test", "date": date}
        (tmp_path / f"{name}_full_test.json").write_text(json.dumps(result))
    monkeypatch.setattr(main, "EVAL_RESULTS", tmp_path)
    assert [r["date"] for r in api.get("/api/evals").json()] == ["2027-01-02T18:30:00"]
