"""From a question to an answer. For now only the "basic" pipeline exists."""

import re
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from decimal import Decimal

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb

from app import prompts
from app.checks import MARKER
from app.config import settings
from app.costs import cost_usd
from app.gemini import Usage, as_query, embed, stream_text
from app.retrieval import basic_search

NOT_FOUND = "NOT_FOUND"
NOT_FOUND_TEXT = (
    "I found no answer in the 15 notices of this demo. That does not mean that no rule exists."
)


@dataclass
class Ask:
    question: str
    model: str
    serial: str
    pipeline: str = "basic"
    top_k: int = 5
    history: tuple[str, ...] = ()  # earlier questions of the same chat


async def run_pipeline(
    conn: AsyncConnection, ask: Ask, role: str = "technician"
) -> AsyncIterator[tuple[str, dict]]:
    """Yield ("step", ...) and ("token", ...) while it works, then one ("done", ...)."""
    if ask.pipeline != "basic":
        raise ValueError(f"The pipeline '{ask.pipeline}' is not built yet.")
    started = time.perf_counter()
    steps: list[dict] = []

    def step(name: str, since: float, detail: dict) -> tuple[str, dict]:
        steps.append({"name": name, "ms": _ms(since), "detail": detail})
        return "step", steps[-1]

    # The search sees the same airplane as the better pipelines, so the comparison is fair.
    # The simple way for a follow-up: put the earlier questions in front of the new one.
    question = " ".join([*ask.history, ask.question])
    question = f"Cessna {ask.model}, serial number {ask.serial}: {question}"

    since = time.perf_counter()
    [vector] = await embed([as_query(question)])
    yield step("embed", since, {"text": question})

    since = time.perf_counter()
    chunks = await basic_search(conn, vector, ask.top_k)
    found = [
        {
            "chunk_id": c["id"],
            "document": c["doc_code"],
            "page": c["page"],
            "similarity": round(c["similarity"], 3),
        }
        for c in chunks
    ]
    yield step("search", since, {"found": found})

    chunks.sort(key=lambda c: c["effective_on"], reverse=True)  # newest first
    since = time.perf_counter()
    usage, answer, sent = Usage(settings.answer_model), "", 0
    prompt = f"SOURCES\n{format_sources(chunks)}\n\nQUESTION\n{question}"
    async for part in stream_text(settings.answer_model, prompts.ANSWER, prompt):
        if isinstance(part, Usage):
            usage = part
            continue
        answer += part
        # Wait for the first letters, so NOT_FOUND never appears on the screen.
        if len(answer) > len(NOT_FOUND) and not answer.lstrip().startswith(NOT_FOUND):
            yield "token", {"text": answer[sent:]}
            sent = len(answer)
    answer = answer.strip()
    outcome = "not_found" if not answer or answer.startswith(NOT_FOUND) else "answered"
    if outcome == "not_found":
        answer = NOT_FOUND_TEXT
    if not sent:
        yield "token", {"text": answer}
    yield step("answer", since, {"input": usage.input_tokens, "output": usage.output_tokens})

    citations = cited_sources(answer, chunks)
    run_id = await save_run(
        conn, ask, role, outcome, answer, citations, steps, usage, cost_usd(usage), _ms(started)
    )
    yield (
        "done",
        {"run_id": run_id, "outcome": outcome, "answer": answer, "citations": citations},
    )


def format_sources(chunks: list[dict]) -> str:
    return "\n\n".join(
        f'<source id="S{n}" document="{c["doc_code"]}" effective="{c["effective_on"]}" '
        f'page="{c["page"]}">\n{c["content"]}\n</source>'
        for n, c in enumerate(chunks, 1)
    )


def cited_sources(answer: str, chunks: list[dict]) -> list[dict]:
    """The sources that the answer really names, with the place in the PDF."""
    numbers = {int(n) for marker in MARKER.findall(answer) for n in re.findall(r"\d+", marker)}
    return [
        {
            "source": f"S{n}",
            "document_id": c["document_id"],
            "document": c["doc_code"],
            "chunk_id": c["id"],
            "page": c["page"],
            "bbox": c["bbox"],
        }
        for n, c in enumerate(chunks, 1)
        if n in numbers
    ]


async def save_run(
    conn: AsyncConnection,
    ask: Ask,
    role: str,
    outcome: str,
    answer: str,
    citations: list[dict],
    steps: list[dict],
    usage: Usage,
    cost: Decimal,
    latency_ms: int,
) -> str:
    row = await (
        await conn.execute(
            """INSERT INTO query_runs (pipeline, question, model, serial, role, outcome, answer,
                   citations, trace, input_tokens, output_tokens, cost_usd, latency_ms)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (
                ask.pipeline,
                ask.question,
                ask.model,
                ask.serial,
                role,
                outcome,
                answer,
                Jsonb(citations),
                Jsonb({"steps": steps, "top_k": ask.top_k}),
                usage.input_tokens,
                usage.output_tokens,
                cost,
                latency_ms,
            ),
        )
    ).fetchone()
    return str(row[0])


def _ms(since: float) -> int:
    return round((time.perf_counter() - since) * 1000)
