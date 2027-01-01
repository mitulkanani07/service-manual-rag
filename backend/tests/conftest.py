"""Tests use their own database, so they never touch the documents you loaded."""

import asyncio
import json
from pathlib import Path

import psycopg
import pytest
import yaml
from fastapi.testclient import TestClient

from app import documents, gemini
from app.config import settings
from app.main import app
from app.retrieval import split_serial

BACKEND = Path(__file__).parent.parent
TEST_URL = settings.database_url.rsplit("/", 1)[0] + "/rag_test"


@pytest.fixture(autouse=True)
def no_real_gemini(monkeypatch):
    """A forgotten fake gives an error and never a bill."""

    def stop():
        raise AssertionError("This test asked the real Gemini")

    monkeypatch.setattr(gemini, "client", stop)


@pytest.fixture(scope="session")
def key() -> dict:
    return yaml.safe_load((BACKEND / "sample" / "answer_key.yaml").read_text())


@pytest.fixture(scope="session")
def test_db(key) -> str:
    with psycopg.connect(settings.database_url, autocommit=True) as admin:
        admin.execute("DROP DATABASE IF EXISTS rag_test")
        admin.execute("CREATE DATABASE rag_test")
    with psycopg.connect(TEST_URL) as conn:
        conn.execute((BACKEND / "db" / "schema.sql").read_text())
        for number, notice in enumerate(key["notices"]):
            _add_notice(conn, notice, number)
    return TEST_URL


def _add_notice(conn: psycopg.Connection, notice: dict, number: int) -> None:
    other = [notice["other_code"]] if "other_code" in notice else []
    doc_id = conn.execute(
        """INSERT INTO documents (doc_code, other_codes, title, doc_type, published_on,
               effective_on, file_path, sha256, page_count, ingest_status)
           VALUES (%s, %s, %s, 'directive', %s, %s, '', '', 1, 'ready') RETURNING id""",
        (notice["code"], other, notice["topic"], notice["published_on"], notice["effective_on"]),
    ).fetchone()[0]
    for rule in notice["applies_to"]:
        for model in rule.get("models", [rule.get("model")]):
            ranges = [None] if rule["serials"] == "all" else rule["serials"]
            for item in ranges:
                first, _, last = str(item).partition("-")
                prefix, low = split_serial(first) if item else ("", None)
                high = split_serial(last or first)[1] if item else None
                conn.execute(
                    """INSERT INTO document_applicability
                       (document_id, model, serial_prefix, serial_from, serial_to, only_if)
                       VALUES (%s, %s, %s, %s, %s, %s)""",
                    (doc_id, model, prefix, low, high, rule.get("only_if")),
                )
    for old in notice["replaces"]:
        conn.execute(
            """INSERT INTO supersessions (new_document_id, old_doc_code, summary, review_status)
               VALUES (%s, %s, '', 'approved')""",
            (doc_id, old),
        )
    vector = json.dumps([1.0 if i == number else 0.01 for i in range(768)])
    codes = [notice["code"], "83278"] if "oil" in notice["topic"] else [notice["code"]]
    conn.execute(
        """INSERT INTO chunks (document_id, pipeline, chunk_index, content, codes, page,
               content_hash, embed_model, embedding)
           VALUES (%s, 'full', 0, %s, %s, 1, '', 'test', %s)""",
        (doc_id, notice["topic"], codes, vector),
    )


@pytest.fixture
def db(test_db):
    """Run one async function with a connection. Every change is undone after the test."""

    def run(work, *before: str):
        async def go():
            async with await psycopg.AsyncConnection.connect(test_db) as conn:
                for sql in before:
                    await conn.execute(sql)
                result = await work(conn)
                await conn.rollback()
                return result

        return asyncio.run(go())

    return run


@pytest.fixture
def api(test_db, monkeypatch, tmp_path):
    """The web API with its own copy of the test database."""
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
