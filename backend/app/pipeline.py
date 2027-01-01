"""From a question to an answer. Each pipeline adds one thing to the one before it.

basic:   the closest meaning, from every document
hybrid:  only documents for this airplane, found by meaning and by exact words
current: hybrid without the notices that were replaced
rewrite: current, but Gemini first turns the question into clear searches
rerank:  rewrite, but Gemini reads the short list again and puts the best paragraphs first
full:    rerank, but it refuses when no paragraph is good, and checks the numbers of the answer
"""

import re
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from decimal import Decimal

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb

from app import prompts
from app.checks import MARKER, check_answer, find_codes
from app.config import settings
from app.costs import cost_usd
from app.gemini import Usage, as_query, embed, stream_text
from app.rerank import rerank
from app.retrieval import (
    Airplane,
    allowed_documents,
    basic_search,
    check_model,
    check_serial,
    full_texts,
    hybrid_search,
    newest_notices,
    notice_fact,
    use_newest,
)
from app.rewrite import rewrite

PIPELINES = ("basic", "hybrid", "current", "rewrite", "rerank", "full")
SHORT_LIST = 20  # paragraphs that reranking reads
NOT_FOUND = "NOT_FOUND"
NOT_FOUND_TEXT = (
    "I found no answer in the 15 notices of this demo. That does not mean that no rule exists."
)
UNCONFIRMED_TEXT = "I found related pages but could not confirm the answer. Please open the source."


@dataclass
class Ask:
    question: str
    model: str
    serial: str
    pipeline: str = "basic"
    top_k: int = 5
    history: tuple[str, ...] = ()  # earlier questions of the same chat
    basic_ignores_role: bool = False  # only to measure the simple way, never for the web


async def run_pipeline(
    conn: AsyncConnection, ask: Ask, role: str = "technician"
) -> AsyncIterator[tuple[str, dict]]:
    """Yield ("step", ...) and ("token", ...) while it works, then one ("done", ...). The answer
    in "done" is the one that counts: the check may replace the text that was already shown."""
    if ask.pipeline not in PIPELINES:
        raise ValueError(f"There is no pipeline '{ask.pipeline}'.")
    started = time.perf_counter()
    steps: list[dict] = []
    usages: list[Usage] = []

    def step(name: str, since: float, detail: dict) -> tuple[str, dict]:
        steps.append({"name": name, "ms": _ms(since), "detail": detail})
        return "step", steps[-1]

    def has(name: str) -> bool:
        """Every pipeline does everything that the ones before it do."""
        return PIPELINES.index(ask.pipeline) >= PIPELINES.index(name)

    # The search sees the same airplane as the better pipelines, so the comparison is fair.
    # The simple way for a follow-up: put the earlier questions in front of the new one.
    words = " ".join([*ask.history, ask.question])
    who = f"Cessna {ask.model}, serial number {ask.serial}"
    question = asked = f"{who}: {words}"
    # The better way: Gemini answers the last question only. Joined in one line, it answered
    # both, and the new one got lost between the old answers.
    if ask.history and has("rewrite"):
        earlier = "\n".join(f"- {q}" for q in ask.history)
        asked = f"{who}: {ask.question}\n\n{prompts.EARLIER}\n{earlier}"

    airplane, allowed, newest, facts, intro = None, [], [], [], ""
    if has("hybrid"):
        since = time.perf_counter()
        airplane = Airplane(ask.model, ask.serial, role)
        await check_serial(conn, airplane)
        if has("rewrite"):
            await check_model(conn, airplane, ask.question)
        allowed = await allowed_documents(conn, airplane, has("current"))
        detail = {"allowed": [d["doc_code"] for d in allowed]}
        if has("current"):
            every = await allowed_documents(conn, airplane, current_only=False)
            detail["replaced"] = [d["doc_code"] for d in every if d not in allowed]
        yield step("filter", since, detail)
        intro = f"{prompts.SELECTED}\n\n"

    if has("current"):
        since = time.perf_counter()
        newest = await newest_notices(conn, find_codes(words), airplane.as_of)
        if newest:
            facts = [notice_fact(row) for row in newest]
            yield step("newest", since, {"notices": newest, "facts": facts})
            intro += f"{prompts.REPLACED.format(facts='\n'.join(facts))}\n\n"

    # One round for most questions. "full" gets a second one when the first finds nothing good.
    chunks, found = [], []
    for last_round in (not has("full"), True):
        searches = [words]
        if has("rewrite"):
            since = time.perf_counter()
            weak = [c["section"] for c in chunks]
            plan, usage = await rewrite(ask.question, ask.history, weak)
            usages.append(usage)
            # Only the search uses the rewrite. Gemini answers the typed words, because a rewrite
            # can be wrong: "the new one" became "the new switch 77041", but that is the old one.
            searches = plan.search_queries
            yield step("rewrite", since, plan.model_dump())
        searches = [use_newest(text, newest) for text in searches]

        since = time.perf_counter()
        search_texts = [f"{who}: {text}" for text in searches]
        vectors = await embed([as_query(text) for text in search_texts])
        yield step("embed", since, {"text": "\n".join(search_texts)})

        since = time.perf_counter()
        if has("hybrid"):
            results = [
                await hybrid_search(
                    conn,
                    airplane,
                    question=text,
                    embedding=vector,
                    codes=find_codes(text),
                    current_only=has("current"),
                )
                for text, vector in zip(searches, vectors, strict=True)
            ]
            keep = SHORT_LIST if has("rerank") else ask.top_k
            chunks = await best_sections(conn, join_results(results), allowed, keep)
        else:
            reader = None if ask.basic_ignores_role else role
            chunks = await basic_search(conn, vectors[0], ask.top_k, reader)
        found = [describe_hit(c) for c in chunks]
        yield step("search", since, {"found": found})

        if has("rerank"):
            since = time.perf_counter()
            ranked, usage = await rerank(question, chunks)
            usages.append(usage)
            chunks = ranked[: ask.top_k]
            found = [
                found[c["place_before"] - 1]
                | {"points": c["points"], "place_before": c["place_before"]}
                for c in chunks
            ]
            yield step("rerank", since, {"found": found})
        if last_round or good_enough(chunks):
            break

    if has("full") and not good_enough(chunks):  # do not even ask the answer model
        answer, outcome, citations = NOT_FOUND_TEXT, "not_found", []
        yield "token", {"text": answer}
    else:
        chunks.sort(key=lambda c: c["effective_on"], reverse=True)  # newest first
        since = time.perf_counter()
        usage, answer, sent = Usage(settings.answer_model), "", 0
        prompt = f"{intro}SOURCES\n{format_sources(chunks)}\n\nQUESTION\n{asked}"
        async for part in stream_text(settings.answer_model, prompts.ANSWER, prompt):
            if isinstance(part, Usage):
                usage = part
                usages.append(usage)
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

        if has("full") and outcome == "answered":
            since = time.perf_counter()
            sources = {n: check_text(c) for n, c in enumerate(chunks, 1)}
            problems = check_answer(answer, sources, " ".join([question, *facts]))
            if problems:
                yield step("check", since, {"problems": problems, "draft": answer})
                # Without a named source, offer everything that Gemini read.
                everything = " ".join(f"[S{n}]" for n in sources)
                citations = citations or cited_sources(everything, chunks)
                answer, outcome = UNCONFIRMED_TEXT, "not_found"
            else:
                yield step("check", since, {"problems": []})

    run_id = await save_run(
        conn, ask, role, outcome, answer, citations, steps, usages, _ms(started)
    )
    yield (
        "done",
        {"run_id": run_id, "outcome": outcome, "answer": answer, "citations": citations},
    )


def good_enough(chunks: list[dict]) -> bool:
    """At least one paragraph contains a part of the answer."""
    return any(c["points"] >= settings.min_rerank_score for c in chunks)


def describe_hit(chunk: dict) -> dict:
    """What the history keeps about one piece that was found."""
    hit = {"chunk_id": chunk["id"], "document": chunk["doc_code"], "page": chunk["page"]}
    if "similarity" in chunk:
        return hit | {"similarity": round(chunk["similarity"], 3)}
    return hit | {
        "section": chunk["section"],
        "from_search": chunk["from_search"],
        "by_meaning": chunk["semantic_rank"],
        "by_words": chunk["keyword_rank"],
        "score": round(float(chunk["rrf_score"]), 4),
    }


def check_text(chunk: dict) -> str:
    """Everything that an answer may repeat from one source. A date stands here in both forms,
    because the database says 2013-08-01 and Gemini writes August 1, 2013."""
    days = [chunk["published_on"], chunk["effective_on"]]
    dates = [text for d in days for text in (str(d), f"{d:%B} {d.day}, {d.year}")]
    old = chunk["replaces"] or []
    parts = [chunk["doc_code"], chunk["title"], *dates, *old, chunk["section"]]
    return "\n".join([*parts, chunk["condition"] or "", chunk["content"]])


def join_results(results: list[list[dict]]) -> list[dict]:
    """One list from several searches, best first. A piece that is found twice keeps its best
    score, because it has to fit only one part of the question."""
    best: dict[int, dict] = {}
    for number, hits in enumerate(results, 1):
        for hit in hits:
            if hit["id"] not in best or hit["rrf_score"] > best[hit["id"]]["rrf_score"]:
                best[hit["id"]] = hit | {"from_search": number}
    return sorted(best.values(), key=lambda c: (-c["rrf_score"], c["id"]))


async def best_sections(
    conn: AsyncConnection, chunks: list[dict], allowed: list[dict], top_k: int
) -> list[dict]:
    """Keep the best chunk of each paragraph or picture, then read the whole text around it."""
    best: dict[tuple, dict] = {}
    for c in chunks:  # best first
        alone = None if c["section_id"] or c["figure_id"] else c["id"]
        kept = best.setdefault((c["section_id"], c["figure_id"], alone), c | {"matched": []})
        kept["matched"].append(c["content"])
    sections = list(best.values())[:top_k]
    texts = await full_texts(conn, [c["id"] for c in sections])
    conditions = {d["id"]: d["only_if"] for d in allowed}
    return [c | texts[c["id"]] | {"condition": conditions[c["document_id"]]} for c in sections]


def format_sources(chunks: list[dict]) -> str:
    def extra(chunk: dict) -> str:
        """The basic pipeline does not know the section and the condition."""
        return "".join(
            f' {name}="{prompts.as_data(chunk[name]).replace(chr(34), chr(39))}"'
            for name in ("section", "condition")
            if chunk.get(name)
        )

    return "\n\n".join(
        f'<source id="S{n}" document="{c["doc_code"]}" effective="{c["effective_on"]}" '
        f'page="{c["page"]}"{extra(c)}>\n{prompts.as_data(c["content"])}\n</source>'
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
            "boxes": c.get("boxes") or [],  # every piece of the paragraph, also on the next page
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
    usages: list[Usage],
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
                sum(u.input_tokens for u in usages),
                sum(u.output_tokens for u in usages),
                sum((cost_usd(u) for u in usages), Decimal(0)),
                latency_ms,
            ),
        )
    ).fetchone()
    return str(row[0])


def _ms(since: float) -> int:
    return round((time.perf_counter() - since) * 1000)
