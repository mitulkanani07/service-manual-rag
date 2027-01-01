"""Demo mode: real answers that were saved once are played again, so nobody needs an API key.

Nothing in this file talks to Gemini except record(), and only the terminal uses that.
"""

import asyncio
import json
import time
from collections.abc import AsyncIterator
from dataclasses import asdict, dataclass
from functools import cache

from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from app.pipeline import Ask, run_pipeline
from app.retrieval import WrongInput
from app.seed import SEED, compare_with_seed

ANSWERS = SEED / "answers.json"
PIPELINES = ("full", "basic")  # basic is for "Compare with basic RAG"
ASK_YOURSELF = "Add a Gemini API key to ask your own questions."
READ_ONLY = "Demo mode cannot change documents. Add a Gemini API key to use your own."
NO_SEED = "Demo mode needs the saved documents. Run: uv run python -m app.cli load-seed"


@dataclass(frozen=True)
class Question:
    question: str
    model: str
    serial: str
    after: str | None = None  # a follow-up only makes sense after this question
    role: str = "technician"


OIL = "My oil switch is an 83278. Do I have to do anything?"
GAP = "How big must the gap around my fuel pipe be?"
BREAKER = "Which size of circuit breaker belongs in the main power box?"
RAILS = "How often must the seat rails be inspected?"
QUESTIONS = (
    Question(OIL, "172R", "17280500"),
    Question("What if I do not know how many hours it has?", "172R", "17280500", OIL),
    Question("And what about the old part 77041?", "172R", "17280500", OIL),
    Question("What is the right tire pressure?", "172R", "17280500"),
    Question(GAP, "172R", "17281450"),
    Question("What if the gap is smaller?", "172R", "17281450", GAP),
    Question(BREAKER, "172S", "172S9500"),
    Question("What if I find another size?", "172S", "172S9500", BREAKER),
    Question(RAILS, "172N", "17273000"),
    Question("And what if there is dirt in them?", "172N", "17273000", RAILS),
    Question("What if I find a crack?", "172N", "17273000", RAILS),
    Question(
        "What does one hour of engine work cost in the workshop?",
        "172R",
        "17280500",
        role="manager",
    ),
)


async def record(conn: AsyncConnection, question: Question, pipeline: str) -> dict:
    """Ask Gemini once and keep every event with the time that passed before it."""
    history = (question.after,) if question.after else ()
    ask = Ask(question.question, question.model, question.serial, pipeline, history=history)
    events, last = [], time.perf_counter()
    async for name, data in run_pipeline(conn, ask, question.role):
        now = time.perf_counter()
        events.append({"wait_ms": round((now - last) * 1000), "name": name, "data": data})
        last = now
    run_id = events[-1]["data"].pop("run_id")
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            """SELECT created_at::text, input_tokens, output_tokens, cost_usd::text, latency_ms
               FROM query_runs WHERE id = %s""",
            (run_id,),
        )
        numbers = await cur.fetchone()
    return asdict(question) | {"pipeline": pipeline} | numbers | {"events": events}


@cache
def saved_answers() -> list[dict]:
    return json.loads(ANSWERS.read_text()) if ANSWERS.exists() else []


def questions_for(role: str) -> list[dict]:
    """The questions that this role can ask in demo mode, with the documents of each answer."""
    return [
        {name: saved[name] for name in ("question", "after", "model", "serial")}
        | {"documents": sorted({c["document"] for c in _done(saved)["citations"]})}
        for saved in saved_answers()
        if saved["pipeline"] == "full" and _may_see(saved, role)
    ]


async def replay(pool: AsyncConnectionPool, ask: Ask, role: str) -> AsyncIterator[tuple[str, dict]]:
    """The same events as run_pipeline, with the same pauses as on the day of the recording."""
    saved = _find(ask, role)
    if not saved:
        raise WrongInput(ASK_YOURSELF)
    for event in saved["events"]:
        await asyncio.sleep(event["wait_ms"] / 1000)
        if event["name"] != "done":
            yield event["name"], event["data"]
    # Only now, so many visitors do not wait for each other's pauses.
    async with pool.connection() as conn:
        run_id = await _copy_run(conn, saved, role)
    yield "done", {"run_id": run_id} | _done(saved)


async def check_ready(conn: AsyncConnection) -> None:
    """A wrong database would show an answer next to the wrong page, so do not even start."""
    if await compare_with_seed(conn) != "same":
        raise RuntimeError(NO_SEED)


def _find(ask: Ask, role: str) -> dict | None:
    earlier = {_plain(question) for question in ask.history}
    for saved in saved_answers():
        if (
            (saved["model"], saved["serial"]) == (ask.model, ask.serial)
            and saved["pipeline"] == ask.pipeline
            and _plain(saved["question"]) == _plain(ask.question)
            and (not saved["after"] or _plain(saved["after"]) in earlier)
            and _may_see(saved, role)
        ):
            return saved
    return None


def _may_see(saved: dict, role: str) -> bool:
    return saved["role"] == "technician" or role == "manager"


def _plain(question: str) -> str:
    return " ".join(question.lower().split())


def _done(saved: dict) -> dict:
    return saved["events"][-1]["data"]


async def _copy_run(conn: AsyncConnection, saved: dict, role: str) -> str:
    """Every replay gets its own run, so its details and its feedback work as always. Its date,
    time and price stay those of the real answer."""
    done = _done(saved)
    steps = [event["data"] for event in saved["events"] if event["name"] == "step"]
    row = await (
        await conn.execute(
            """INSERT INTO query_runs (pipeline, question, model, serial, role, outcome, answer,
                   citations, trace, input_tokens, output_tokens, cost_usd, latency_ms, created_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (
                saved["pipeline"],
                saved["question"],
                saved["model"],
                saved["serial"],
                role,
                done["outcome"],
                done["answer"],
                Jsonb(done["citations"]),
                Jsonb({"steps": steps, "top_k": Ask.top_k, "replay": True}),
                saved["input_tokens"],
                saved["output_tokens"],
                saved["cost_usd"],
                saved["latency_ms"],
                saved["created_at"],
            ),
        )
    ).fetchone()
    return str(row[0])
