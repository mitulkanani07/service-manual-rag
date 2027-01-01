"""Ask the test questions, score the answers and save everything in evals/results/."""

import asyncio
import json
import subprocess
import time
from collections.abc import Callable
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from app import cache
from app.config import settings
from app.costs import cost_usd
from app.pipeline import Ask, run_pipeline
from evals.judge import judge
from evals.scoring import (
    Question,
    compare_runs,
    load_questions,
    proves,
    score_one,
    summary,
)

RESULTS = Path(__file__).parent / "results"
AT_ONCE = 3
TRIES = 5
TRY_AGAIN = {408, 429, 500, 502, 503, 504, 529}  # too many requests, or Google is busy


async def ask_one(conn: psycopg.AsyncConnection, question: Question, pipeline: str) -> dict:
    """One question from start to score."""
    request = Ask(
        question.question,
        question.model,
        question.serial,
        pipeline,
        history=tuple(question.history),
        basic_ignores_role=True,  # the baseline knows no roles, and the score must show it
    )
    started = time.perf_counter()
    hits, done = [], {}
    async for name, data in run_pipeline(conn, request, question.role):
        if name == "step" and data["name"] in ("search", "rerank"):  # the last one counts
            hits = data["detail"]["found"]
        elif name == "done":
            done = data
    seconds = time.perf_counter() - started

    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT input_tokens, output_tokens, cost_usd FROM query_runs WHERE id = %s",
            (done["run_id"],),
        )
        run = await cur.fetchone()
        # The full pipeline finds a small piece, but Gemini reads the whole paragraph around it.
        await cur.execute(
            """SELECT c.id, d.doc_code, d.effective_on,
                      coalesce(s.content, f.ai_text, c.content) AS text
               FROM chunks c JOIN documents d ON d.id = c.document_id
               LEFT JOIN sections s ON s.id = c.section_id
               LEFT JOIN figures f ON f.id = c.figure_id
               WHERE c.id = ANY(%s)""",
            ([h["chunk_id"] for h in hits],),
        )
        pieces = {row["id"]: row for row in await cur.fetchall()}

    found = [pieces[h["chunk_id"]] for h in hits]
    cited = [
        {**pieces[c["chunk_id"]], "source": c["source"], "condition": c["condition"]}
        for c in done["citations"]
    ]
    return {
        "outcome": done["outcome"],
        "answer": done["answer"],
        "score": score_one(question, done["outcome"], done["answer"], found, cited),
        "found": [
            {
                **{name: value for name, value in h.items() if name != "chunk_id"},
                "proves_answer": any(
                    proves(s, h["document"], pieces[h["chunk_id"]]["text"])
                    for s in question.sources
                ),
            }
            for h in hits
        ],
        "cited": [f"{c['source']} = {c['document']}, page {c['page']}" for c in done["citations"]],
        "input_tokens": run["input_tokens"],
        "output_tokens": run["output_tokens"],
        "cost_usd": float(run["cost_usd"]),
        "seconds": round(seconds, 2),
        "_cited_texts": cited,
    }


async def ask_and_forget(question: Question, pipeline: str) -> dict:
    """Test questions do not belong in the history of real questions, so nothing is kept."""
    async with await psycopg.AsyncConnection.connect(settings.database_url) as conn:
        result = await ask_one(conn, question, pipeline)
        await conn.rollback()
        return result


async def with_retries(work: Callable):
    """Wait 5, 10, 20 and 40 seconds when Google says: too many requests."""
    for attempt in range(TRIES):
        try:
            return await work()
        except Exception as error:
            code = getattr(error, "status_code", None) or getattr(error, "code", None)
            if code not in TRY_AGAIN or attempt == TRIES - 1:
                raise
            await asyncio.sleep(5 * 2**attempt)


async def run_one(question: Question, pipeline: str, slots: asyncio.Semaphore) -> dict:
    result = question.model_dump(exclude={"split", "sources"}) | {
        "from_cache": False,
        "judge_cost_usd": 0.0,
    }
    async with slots:
        log: list[bool] = []
        cache.from_disk.set(log)
        try:
            result |= await with_retries(lambda: ask_and_forget(question, pipeline))
            result["from_cache"] = any(log)
            cited = result.pop("_cited_texts")
            if result["outcome"] == "answered":
                asked = " ".join([*question.history, question.question])
                asked = f"Cessna {question.model}, serial number {question.serial}: {asked}"
                claims, usage = await with_retries(lambda: judge(asked, result["answer"], cited))
                result["claims"] = claims
                result["judge_cost_usd"] = float(cost_usd(usage))
        except Exception as error:  # a crash is a wrong answer, not a missing question
            result["error"] = f"{type(error).__name__}: {error}"
            result["score"] = {"correct": False}
        result["new_calls"] = log.count(False)
    return result


def git(*args: str) -> str:
    done = subprocess.run(["git", *args], capture_output=True, text=True, cwd=RESULTS)
    return done.stdout.strip()


async def run_all(
    pipeline: str, split: str, fresh: bool, log: Callable[[str], None], repeat: int = 1
) -> Path:
    """Ask all questions, `repeat` times. The file is written after each run, so a test that
    stops in the middle keeps the runs that are already paid."""
    cache.mode = "fresh" if fresh else "on"
    started, slots, results = datetime.now(), asyncio.Semaphore(AT_ONCE), []
    day = started.strftime("%Y-%m-%d-%H%M" if fresh else "%Y-%m-%d")
    file = RESULTS / f"{day}_{pipeline}_{split}.json"
    about = {
        "pipeline": pipeline,
        "split": split,
        "date": started.isoformat(timespec="seconds"),
        "git_commit": git("rev-parse", "--short", "HEAD"),
        "uncommitted_changes": bool(git("status", "--porcelain", "--", "../..", ":!.")),
        "models": {
            "answer": settings.answer_model,
            "fast": settings.fast_model,
            "judge": settings.judge_model,
            "embedding": settings.embed_model,
        },
        "settings": {
            "top_k": Ask("", "", "").top_k,
            "questions_at_once": AT_ONCE,
            "repeat": repeat,
        },
    }

    async def one(question: Question, run: int) -> dict:
        result = {"run": run} | await run_one(question, pipeline, slots)
        mark = "crash" if "error" in result else "ok" if result["score"]["correct"] else "WRONG"
        log(f"  {mark:<6}{question.id:<15}{question.question[:70]}")
        return result

    for run in range(1, repeat + 1):
        if repeat > 1:
            log(f"\nRun {run} of {repeat}")
        async with asyncio.TaskGroup() as group:
            tasks = [group.create_task(one(q, run)) for q in load_questions(split)]
        results += [task.result() for task in tasks]
        save(file, about, results)
    return file


def save(file: Path, about: dict, results: list[dict]) -> None:
    paid = sum(Decimal(str(r.get("cost_usd", 0) + r["judge_cost_usd"])) for r in results)
    report = about | {
        "new_gemini_calls": sum(r["new_calls"] for r in results),
        "price_without_cache_usd": float(round(paid, 4)),
        "runs": compare_runs(results),
        "summary": summary(results),
        "questions": results,
    }
    file.parent.mkdir(exist_ok=True)
    file.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")


def table(report: dict) -> str:
    """The summary as text for the terminal."""
    s = report["summary"]

    def line(name: str, value: dict | None) -> str:
        if not value:
            return f"  {name:<34}-"
        return f"  {name:<34}{value['yes']:>3} of {value['of']:<4}{value['percent']:>4}%"

    speed = "not measured, the answers came from the disk"
    if s["median_seconds"]:
        speed = f"{s['median_seconds']} s median, {s['p95_seconds']} s for the slowest 5%"
    lines = [
        *several_runs(report.get("runs")),
        line("Correct, all questions", s["correct"]),
        "",
        "Search",
        line("Right text was found", s["source_found"]),
        f"  {'Rank quality (1.0 = always first)':<34}{s['rank_quality_mrr']}",
        "",
        "Answer",
        line("Correct value", s["correct_value"]),
        line("Names a correct source", s["correct_source"]),
        line("Refused when it should", s["correct_refusal"]),
        line("Refused, but an answer exists", s["wrong_refusal"]),
        line("Claims supported (Gemini judge)", s["faithfulness"]),
        "",
        "By type of question",
        *(line(kind, value) for kind, value in s["by_type"].items()),
        "",
        f"  Speed: {speed}",
        f"  Cost: ${s['cost_per_question_usd']} for each question, without vectors",
        f"  New Gemini calls: {report['new_gemini_calls']}. Crashed: {s['crashed']}",
    ]
    return "\n".join(lines)


def several_runs(runs: dict | None) -> list[str]:
    """The average and the result of each run. Nothing for a single run."""
    if not runs or len(runs["correct"]) == 1:
        return []
    times, of = len(runs["correct"]), runs["of"]
    return [
        f"  {'Average of ' + str(times) + ' runs':<34}{runs['average']:g} of {of}",
        f"  {'Correct in each run':<34}{', '.join(map(str, runs['correct']))}",
        f"  {'Not the same in every run':<34}{runs['sometimes_right']} of {of} questions",
        "",
        f"All numbers below count {times * of} answers: {of} questions, {times} times each.",
        "",
    ]
