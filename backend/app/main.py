"""The web API. It checks the request and the role, then calls the same code as the terminal."""

import json
import logging
from collections.abc import AsyncIterator
from contextlib import aclosing, asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from fastapi import Depends, FastAPI, Form, Header, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from pydantic import BaseModel, BeforeValidator, Field, StringConstraints

from app import demo
from app.config import settings
from app.documents import (
    add_document,
    decide_document,
    delete_document,
    document_file,
    figure_file,
    load_documents,
    notice_changes,
)
from app.ingest import BACKEND, MAX_BYTES, AccessLevel
from app.links import decide_link, load_links
from app.pipeline import Ask, run_pipeline
from app.retrieval import Airplane, WrongInput, check_serial, my_airplane, typing_hint

log = logging.getLogger("uvicorn.error")
EVAL_RESULTS = BACKEND / "evals" / "results"
NOTE = "Only from the 15 notices of this demo. The list is not complete."
GENERAL_ERROR = "Something went wrong. Please try again."
TOO_SLOW = "The AI is very slow right now. Please try again in a few minutes."
SAMPLE_AIRPLANES = [
    {"model": "172R", "serial": "17280500"},
    {"model": "172R", "serial": "17281450"},
    {"model": "172S", "serial": "172S9500"},
    {"model": "172N", "serial": "17273000"},
]


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Keep a few database connections open, so a request does not have to wait for a new one."""
    async with AsyncConnectionPool(
        settings.database_url, kwargs={"autocommit": True}, max_size=10, timeout=5, open=False
    ) as app.state.pool:
        if settings.demo_mode:
            async with app.state.pool.connection() as conn:
                await demo.check_ready(conn)
        yield


app = FastAPI(title="Airplane Safety Rules Assistant", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(WrongInput)
async def wrong_input(_: Request, error: WrongInput) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=422)


@app.exception_handler(TimeoutError)
async def too_slow(_: Request, error: TimeoutError) -> JSONResponse:
    log.error("%s", error)  # the reason is only for the owner of the app
    return JSONResponse({"detail": TOO_SLOW}, status_code=504)


# ---------- What a request may contain ----------


async def connection(request: Request) -> AsyncIterator[AsyncConnection]:
    async with request.app.state.pool.connection() as conn:
        yield conn


def role_of(x_demo_role: Annotated[AccessLevel, Header()] = "technician") -> str:
    """Only imitates a login: anyone can write "manager" here. In a real project the role comes
    from a checked login. Everything after this function stays the same."""
    return x_demo_role


def only_manager(role: Annotated[str, Depends(role_of)]) -> None:
    if role != "manager":
        raise HTTPException(403, "Only a manager can do this.")


def not_in_demo() -> None:
    """Reading a new file needs Gemini, and the saved answers need their documents."""
    if settings.demo_mode:
        raise HTTPException(403, demo.READ_ONLY)


def clean(text: object) -> object:
    return text.strip().upper() if isinstance(text, str) else text


Db = Annotated[AsyncConnection, Depends(connection)]
Role = Annotated[str, Depends(role_of)]
MANAGER = [Depends(only_manager)]
CHANGE = [*MANAGER, Depends(not_in_demo)]
# 172R, FRA150L, 210-5A, T337H-SP
Model = Annotated[
    str,
    StringConstraints(pattern=r"^[A-Z]{0,3}\d{3}[A-Z]{0,2}(-[A-Z0-9]{1,2})?$"),
    BeforeValidator(clean),
]
Serial = Annotated[str, StringConstraints(pattern=r"^[A-Z0-9]{1,12}$"), BeforeValidator(clean)]


class Turn(BaseModel):
    role: Literal["user", "assistant"]
    text: str = Field(max_length=4000)


class AskRequest(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]
    model: Model
    serial: Serial
    pipeline: Literal["basic", "hybrid", "current", "rewrite", "rerank", "full"] = "full"
    history: list[Turn] = Field(default=[], max_length=6)


class Feedback(BaseModel):
    value: Literal[-1, 1]


class Decision(BaseModel):
    decision: Literal["approve", "reject"]


# ---------- Questions ----------


@app.post("/api/ask")
async def ask(body: AskRequest, role: Role, request: Request) -> StreamingResponse:
    """Streams the events step, token and done. The answer in done is the one that counts."""
    earlier = tuple(turn.text for turn in body.history if turn.role == "user")
    question = Ask(body.question, body.model, body.serial, body.pipeline, history=earlier)
    return StreamingResponse(
        answer_events(request.app.state.pool, question, role),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache"},
    )


async def answer_events(pool: AsyncConnectionPool, question: Ask, role: str) -> AsyncIterator[str]:
    """The answer starts with "200 OK", so a later problem can only be sent as an event."""
    answer = demo.replay if settings.demo_mode else new_answer
    try:
        async with aclosing(answer(pool, question, role)) as events:
            async for name, data in events:
                yield as_event(name, data)
    except WrongInput as error:
        yield as_event("error", {"message": str(error)})
    except TimeoutError as error:
        log.error("%s", error)
        yield as_event("error", {"message": TOO_SLOW})
    except Exception:
        log.exception("A question failed")  # the details stay on the server
        yield as_event("error", {"message": GENERAL_ERROR})


async def new_answer(
    pool: AsyncConnectionPool, question: Ask, role: str
) -> AsyncIterator[tuple[str, dict]]:
    async with (
        pool.connection() as conn,
        aclosing(run_pipeline(conn, question, role)) as events,
    ):
        async for event in events:
            yield event


def as_event(name: str, data: dict) -> str:
    return f"event: {name}\ndata: {json.dumps(data)}\n\n"


@app.get("/api/runs/{run_id}")
async def get_run(run_id: UUID, conn: Db, role: Role) -> dict:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            """SELECT * FROM query_runs
               WHERE id = %s AND (role = 'technician' OR %s = 'manager')""",
            (run_id, role),
        )
        return found(await cur.fetchone())


@app.post("/api/runs/{run_id}/feedback", status_code=204)
async def give_feedback(run_id: UUID, body: Feedback, conn: Db, role: Role) -> None:
    result = await conn.execute(
        """UPDATE query_runs SET feedback = %s
           WHERE id = %s AND (role = 'technician' OR %s = 'manager')""",
        (body.value, run_id, role),
    )
    found(result.rowcount)


@app.get("/api/demo")
async def demo_questions(role: Role) -> dict:
    """The screens offer only these questions in demo mode."""
    on = settings.demo_mode
    return {"demo": on, "questions": demo.questions_for(role) if on else []}


# ---------- Airplanes and notices ----------


@app.get("/api/airplanes")
async def airplanes() -> list[dict]:
    return SAMPLE_AIRPLANES


@app.get("/api/airplanes/{model}/{serial}/notices")
async def airplane_notices(model: Model, serial: Serial, conn: Db, role: Role) -> dict:
    """No AI. only_if means that a person must first check if this part is installed."""
    airplane = Airplane(model, serial, role)
    await check_serial(conn, airplane)
    return {
        "note": NOTE,
        "hint": await typing_hint(conn, airplane),
        "notices": await my_airplane(conn, airplane),
    }


@app.get("/api/notices/{code}/changes")
async def changes(code: str, conn: Db, role: Role) -> dict:
    return found(await notice_changes(conn, code, role))


# ---------- Documents ----------


@app.get("/api/documents")
async def documents(conn: Db, role: Role) -> list[dict]:
    hidden = {"file_path", "sha256"}
    return [
        {name: value for name, value in doc.items() if name not in hidden}
        for doc in await load_documents(conn, role)
    ]


@app.get("/api/documents/{document_id}/file")
async def pdf(document_id: int, conn: Db, role: Role) -> FileResponse:
    return send_file(await document_file(conn, document_id, role))


@app.get("/api/figures/{figure_id}/image")
async def figure(figure_id: int, conn: Db, role: Role) -> FileResponse:
    return send_file(await figure_file(conn, figure_id, role))


@app.post("/api/documents", status_code=201, dependencies=CHANGE)
async def upload(
    file: UploadFile, conn: Db, access_level: Annotated[AccessLevel | None, Form()] = None
) -> dict:
    """Takes up to a minute, because Gemini reads the document. This costs money."""
    if (file.size or 0) > MAX_BYTES:
        raise HTTPException(413, "The file is larger than 20 MB.")
    result = await add_document(conn, await file.read(), access_level)
    return {
        "doc_code": result.doc_code,
        "already_loaded": result.skipped,
        "problems": result.problems,
    }


@app.patch("/api/documents/{document_id}", dependencies=CHANGE)
async def review_document(document_id: int, body: Decision, conn: Db) -> dict:
    status = await decide_document(conn, document_id, body.decision == "approve")
    if not status:
        raise HTTPException(409, "This document does not wait for a decision.")
    return {"ingest_status": status}


@app.delete("/api/documents/{document_id}", status_code=204, dependencies=CHANGE)
async def remove_document(document_id: int, conn: Db) -> None:
    try:
        found(await delete_document(conn, document_id))
    except ValueError as error:
        raise HTTPException(409, str(error)) from None


# ---------- Links: the new notice replaces the old one ----------


@app.get("/api/supersessions", dependencies=MANAGER)
async def waiting_links(conn: Db) -> list[dict]:
    return [link for link in await load_links(conn) if link["review_status"] == "suggested"]


@app.patch("/api/supersessions/{link_id}", dependencies=CHANGE)
async def review_link(link_id: int, body: Decision, conn: Db) -> dict:
    link = found(next((x for x in await load_links(conn) if x["id"] == link_id), None))
    status = {"approve": "approved", "reject": "rejected"}[body.decision]
    try:
        await decide_link(conn, link, status)
    except ValueError as error:
        raise HTTPException(409, str(error)) from None
    return {"review_status": status}


# ---------- Scores and health ----------


@app.get("/api/evals")
async def evals() -> list[dict]:
    """The newest saved result of each pipeline."""
    newest = {}
    results = [json.loads(file.read_text()) for file in EVAL_RESULTS.glob("*.json")]
    for result in sorted(results, key=lambda r: r["date"]):
        newest[result["pipeline"], result["split"]] = result
    return list(newest.values())


@app.get("/api/health")
async def health(conn: Db) -> dict:
    await conn.execute("SELECT 1")
    return {"database": "ok"}


# ---------- Small helpers ----------


def found[T](value: T | None) -> T:
    """The same answer for "does not exist" and "not for you", so nobody can guess."""
    if not value:
        raise HTTPException(404, "Not found.")
    return value


def send_file(path: Path | None) -> FileResponse:
    # no-cache: the browser must ask again, because the role may have changed.
    return FileResponse(found(path), headers={"Cache-Control": "no-cache"})
