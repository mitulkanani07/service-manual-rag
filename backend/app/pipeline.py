"""From a question to an answer. "basic", "hybrid" and "current" are built, more follow.

basic:   the closest meaning, from every document
hybrid:  only documents for this airplane, found by meaning and by exact words
current: hybrid without the notices that were replaced
"""

import re
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from decimal import Decimal

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb

from app import prompts
from app.checks import MARKER, find_codes
from app.config import settings
from app.costs import cost_usd
from app.gemini import Usage, as_query, embed, stream_text
from app.retrieval import (
    Airplane,
    allowed_documents,
    basic_search,
    check_serial,
    full_texts,
    hybrid_search,
    newest_notices,
    notice_fact,
    use_newest,
)

PIPELINES = ("basic", "hybrid", "current")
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
    if ask.pipeline not in PIPELINES:
        raise ValueError(f"The pipeline '{ask.pipeline}' is not built yet.")
    started = time.perf_counter()
    steps: list[dict] = []

    def step(name: str, since: float, detail: dict) -> tuple[str, dict]:
        steps.append({"name": name, "ms": _ms(since), "detail": detail})
        return "step", steps[-1]

    # The search sees the same airplane as the better pipelines, so the comparison is fair.
    # The simple way for a follow-up: put the earlier questions in front of the new one.
    words = " ".join([*ask.history, ask.question])
    who = f"Cessna {ask.model}, serial number {ask.serial}"
    question = f"{who}: {words}"

    allowed, intro, search_words = [], "", words
    current_only = ask.pipeline == "current"
    if ask.pipeline != "basic":
        since = time.perf_counter()
        airplane = Airplane(ask.model, ask.serial, role)
        await check_serial(conn, airplane)
        allowed = await allowed_documents(conn, airplane, current_only)
        detail = {"allowed": [d["doc_code"] for d in allowed]}
        if current_only:
            every = await allowed_documents(conn, airplane, current_only=False)
            detail["replaced"] = [d["doc_code"] for d in every if d not in allowed]
        yield step("filter", since, detail)
        intro = f"{prompts.SELECTED}\n\n"

    if current_only:
        since = time.perf_counter()
        newest = await newest_notices(conn, find_codes(words), airplane.as_of)
        if newest:
            facts = [notice_fact(row) for row in newest]
            yield step("newest", since, {"notices": newest, "facts": facts})
            intro += f"{prompts.REPLACED.format(facts='\n'.join(facts))}\n\n"
            search_words = use_newest(words, newest)

    since = time.perf_counter()
    search_text = f"{who}: {search_words}"
    [vector] = await embed([as_query(search_text)])
    yield step("embed", since, {"text": search_text})

    since = time.perf_counter()
    if ask.pipeline == "basic":
        chunks = await basic_search(conn, vector, ask.top_k)
        scores = [{"similarity": round(c["similarity"], 3)} for c in chunks]
    else:
        chunks = await hybrid_search(
            conn,
            airplane,
            question=search_words,
            embedding=vector,
            codes=find_codes(search_words),
            current_only=current_only,
        )
        chunks = await best_sections(conn, chunks, allowed, ask.top_k)
        scores = [
            {
                "section": c["section"],
                "by_meaning": c["semantic_rank"],
                "by_words": c["keyword_rank"],
                "score": round(float(c["rrf_score"]), 4),
            }
            for c in chunks
        ]
    found = [
        {"chunk_id": c["id"], "document": c["doc_code"], "page": c["page"], **score}
        for c, score in zip(chunks, scores, strict=True)
    ]
    yield step("search", since, {"found": found})

    chunks.sort(key=lambda c: c["effective_on"], reverse=True)  # newest first
    since = time.perf_counter()
    usage, answer, sent = Usage(settings.answer_model), "", 0
    prompt = f"{intro}SOURCES\n{format_sources(chunks)}\n\nQUESTION\n{question}"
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


async def best_sections(
    conn: AsyncConnection, chunks: list[dict], allowed: list[dict], top_k: int
) -> list[dict]:
    """Keep the best chunk of each paragraph or picture, then read the whole text around it."""
    best: dict[tuple, dict] = {}
    for c in chunks:  # best first
        alone = None if c["section_id"] or c["figure_id"] else c["id"]
        best.setdefault((c["section_id"], c["figure_id"], alone), c)
    kept = list(best.values())[:top_k]
    texts = await full_texts(conn, [c["id"] for c in kept])
    conditions = {d["id"]: d["only_if"] for d in allowed}
    return [c | texts[c["id"]] | {"condition": conditions[c["document_id"]]} for c in kept]


def format_sources(chunks: list[dict]) -> str:
    def extra(chunk: dict) -> str:
        """The basic pipeline does not know the section and the condition."""
        return "".join(
            f' {name}="{chunk[name].replace(chr(34), chr(39))}"'
            for name in ("section", "condition")
            if chunk.get(name)
        )

    return "\n\n".join(
        f'<source id="S{n}" document="{c["doc_code"]}" effective="{c["effective_on"]}" '
        f'page="{c["page"]}"{extra(c)}>\n{c["content"]}\n</source>'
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
            "condition": c.get("condition"),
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
