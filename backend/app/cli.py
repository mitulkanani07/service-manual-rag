"""All commands. Run them from the backend folder: uv run python -m app.cli --help"""

import asyncio
import json
from collections.abc import Coroutine
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Annotated

import psycopg
import typer
from psycopg.types.json import Jsonb

from app.config import settings
from app.costs import cost_usd
from app.demo import ANSWERS, QUESTIONS, record
from app.demo import PIPELINES as DEMO_PIPELINES
from app.documents import decide_document, load_documents
from app.ingest import ingest_file, write_short
from app.links import decide_link, load_links
from app.pipeline import PIPELINES, UNCONFIRMED_TEXT, Ask, run_pipeline
from app.retrieval import Airplane, check_serial, my_airplane
from app.seed import SEED, compare_with_seed, load_seed
from app.seed import export_seed as write_seed

app = typer.Typer(no_args_is_help=True, add_completion=False)


@app.callback()
def main() -> None:
    """Airplane safety rules: load the documents, check them and ask questions."""


def run(work: Coroutine) -> None:
    asyncio.run(work)


@app.command()
def ingest(
    path: Annotated[Path, typer.Argument(help="One PDF or a folder with PDFs")],
    manager_only: Annotated[
        list[str] | None, typer.Option(help="File name that only managers may read. Can repeat.")
    ] = None,
    force: Annotated[bool, typer.Option(help="Read again, also when nothing changed")] = False,
) -> None:
    """Read PDFs with Gemini and save them. Files that did not change are skipped."""
    files = sorted(path.glob("*.pdf")) if path.is_dir() else [path]
    private = set(manager_only or [])
    if unknown := private - {f.name for f in files}:
        raise typer.BadParameter(f"not in this folder: {', '.join(sorted(unknown))}")

    async def work() -> int:
        total, failed = Decimal(0), 0
        async with await psycopg.AsyncConnection.connect(
            settings.database_url, autocommit=True
        ) as conn:
            for file in files:
                typer.echo(file.name)
                # Without the option the level stays open. The review then points at it.
                access = "manager" if file.name in private else "technician" if private else None
                try:
                    result = await ingest_file(
                        conn, file, access, force, log=lambda line: typer.echo(f"   {line}")
                    )
                except Exception as error:  # one bad file must not stop the others
                    failed += 1
                    typer.secho(f"   failed, nothing was saved: {error}", fg="red")
                    continue
                if result.skipped:
                    typer.echo("   already loaded, skipped")
                    continue
                total += sum((cost_usd(u) for u in result.usages), Decimal(0))
                for problem in result.problems:
                    typer.secho(f"   check: {problem}", fg="red")
        typer.echo(f"Cost of the Gemini text calls: ${total:.4f} (vectors are not included)")
        return failed

    if asyncio.run(work()):
        raise typer.Exit(1)


@app.command()
def review(
    codes: Annotated[list[str] | None, typer.Argument(help="Document numbers. Empty: all")] = None,
    approve: Annotated[bool, typer.Option(help="Approve without a question")] = False,
) -> None:
    """Show what Gemini read in each waiting document, and approve or reject it."""

    async def work() -> None:
        async with await psycopg.AsyncConnection.connect(
            settings.database_url, autocommit=True
        ) as conn:
            documents = [
                doc
                for doc in await load_documents(conn, "manager", codes)
                if doc["ingest_status"] == "needs_review"
            ]
            if not documents:
                typer.echo("No document waits for review.")
            for doc in documents:
                show(doc)
                correct = approve or typer.confirm("Is this correct?")
                status = await decide_document(conn, doc["id"], correct)
                typer.secho(f"{doc['doc_code']} is now {status}\n", bold=True)

    run(work())


def show(doc: dict) -> None:
    typer.secho(f"{doc['doc_code']}  {doc['title']}", bold=True)
    typer.echo(f"  {doc['doc_type']}, readers: {doc['access_level']}, {doc['file_path']}")
    typer.echo(f"  published {doc['published_on']}, counts from {doc['effective_on']}")
    for name in ("airplanes", "links"):
        for line in doc[name] or []:
            typer.echo(f"  {name[:-1]}: {line}")
    if card := doc["card"]:
        if short := card.get("short"):
            typer.echo(f"  short: {short['name']} ({short['place']}), {short['how_often']}")
            typer.echo(f"         {short['todo']} Why: {short['why']}")
        typer.echo(f"  danger: {card['danger']}")
        for action in card["actions"]:
            parts = f" Parts: {', '.join(action['parts'])}" if action["parts"] else ""
            typer.echo(
                f"  - {action['section_ref']} {action['do']} When: {action['deadline']}{parts}"
            )
    for problem in (doc["ingest_error"] or "").splitlines():
        typer.secho(f"  check: {problem}", fg="red")


@app.command()
def shorts(
    codes: Annotated[
        list[str] | None, typer.Argument(help="Numbers to write again. Empty: only missing texts")
    ] = None,
) -> None:
    """Write the short text that the owner sees first. One small Gemini call for each notice."""

    async def work() -> None:
        async with await psycopg.AsyncConnection.connect(
            settings.database_url, autocommit=True
        ) as conn:
            docs = [
                doc
                for doc in await load_documents(conn, "manager", codes)
                if doc["card"] and (codes or "short" not in doc["card"])
            ]
            texts = await asyncio.gather(*(write_short(d["title"], d["card"]) for d in docs))
            for doc, (short, problems, _) in zip(docs, texts, strict=True):
                doc["card"]["short"] = short.model_dump()
                await conn.execute(
                    "UPDATE documents SET card = %s WHERE id = %s", (Jsonb(doc["card"]), doc["id"])
                )
                show(doc | {"ingest_error": "\n".join(problems)})
        total = sum((cost_usd(u) for _, _, usages in texts for u in usages), Decimal(0))
        typer.echo(f"Cost of the Gemini calls: ${total:.4f}")

    run(work())


@app.command()
def links(
    codes: Annotated[
        list[str] | None, typer.Argument(help="Notice numbers. Also shows decided links")
    ] = None,
    approve: Annotated[bool, typer.Option(help="Approve without a question")] = False,
) -> None:
    """Show which notice replaces which, and approve or reject each link."""

    async def work() -> None:
        async with await psycopg.AsyncConnection.connect(
            settings.database_url, autocommit=True
        ) as conn:
            found = await load_links(conn, codes)
            waiting = [link for link in found if codes or link["review_status"] == "suggested"]
            if not waiting:
                typer.echo("No link waits for a decision.")
            for link in waiting:
                show_link(link)
                if approve:
                    answer = "skip" if link["problems"] else "approve"
                else:
                    choices = (
                        ["reject", "skip"] if link["problems"] else ["approve", "reject", "skip"]
                    )
                    answer = ask_choice("  Decision", choices)
                if answer != "skip":
                    status = {"approve": "approved", "reject": "rejected"}[answer]
                    await decide_link(conn, link, status)
                    link["review_status"] = status
                typer.secho(f"  This link is {link['review_status']}\n", bold=True)

    run(work())


def ask_choice(text: str, choices: list[str]) -> str:
    """Ask again until the answer is one of the choices."""
    while (answer := typer.prompt(f"{text} ({', '.join(choices)})").strip().lower()) not in choices:
        typer.echo("  Please type one of the words.")
    return answer


def show_link(link: dict) -> None:
    typer.secho(f"{link['new_code']} replaces {link['old_code']}", bold=True)
    typer.echo(f"  topic: {link['title']}")
    typer.echo(f"  old notice counts from: {link['old_effective_on'] or 'not loaded'}")
    typer.echo(f"  new notice counts from: {link['effective_on']}")
    typer.echo(f'  the new notice says: "{link["proof"]}"')
    typer.echo(f"  what changed: {link['summary']}")
    for problem in link["problems"]:
        typer.secho(f"  check: {problem}", fg="red")


@app.command()
def airplane(
    model: Annotated[str, typer.Argument(help="Airplane model, such as 172R")],
    serial: Annotated[str, typer.Argument(help="Serial number, such as 17280500")],
    on: Annotated[
        datetime | None, typer.Option(formats=["%Y-%m-%d"], help="Another day. Empty: today")
    ] = None,
) -> None:
    """List the notices that count for one airplane on one day. No AI, so it is free."""
    day = on.date() if on else date.today()
    plane = Airplane(model.upper(), serial.upper(), as_of=day)

    async def work() -> list[dict]:
        async with await psycopg.AsyncConnection.connect(settings.database_url) as conn:
            await check_serial(conn, plane)
            return await my_airplane(conn, plane)

    try:
        rows = asyncio.run(work())
    except ValueError as error:
        typer.secho(str(error), fg="red", err=True)
        raise typer.Exit(1) from None
    typer.secho(
        f"{plane.model} {plane.serial} on {day}, only from the notices of this demo", bold=True
    )
    if not rows:
        typer.echo("  No notice found. That does not mean that no rule exists.")
    for row in rows:
        old = f"  (replaces {', '.join(row['replaces'])})" if row["replaces"] else ""
        typer.echo(f"  {row['doc_code']}  from {row['effective_on']}  {row['title']}{old}")
        if row["only_if"]:
            typer.echo(f"              only if: {row['only_if']}")


@app.command()
def ask(
    question: str,
    model: Annotated[str, typer.Option(help="Airplane model, such as 172R")],
    serial: Annotated[str, typer.Option(help="Serial number, such as 17280500")],
    pipeline: Annotated[str, typer.Option(help=f"One of: {', '.join(PIPELINES)}")] = "basic",
    top_k: Annotated[int, typer.Option(help="How many pieces of text Gemini may read")] = 5,
    role: Annotated[str, typer.Option(help="technician or manager")] = "technician",
    before: Annotated[
        list[str] | None, typer.Option(help="An earlier question of the chat. Can repeat.")
    ] = None,
) -> None:
    """Ask one question. Shows the pieces that were found, then the answer."""

    async def work() -> None:
        async with await psycopg.AsyncConnection.connect(
            settings.database_url, autocommit=True
        ) as conn:
            request = Ask(
                question,
                model.upper(),
                serial.upper(),
                pipeline,
                top_k,
                tuple(before or ()),
                basic_ignores_role=True,  # shows the weakness of the simple way
            )
            async for name, data in run_pipeline(conn, request, role):
                if name == "token":
                    typer.echo(data["text"], nl=False)
                elif name == "step" and data["name"] == "filter":
                    allowed = data["detail"]["allowed"]
                    typer.echo(f"  Documents for this airplane: {', '.join(allowed) or 'none'}")
                    if replaced := data["detail"].get("replaced"):
                        typer.echo(f"  Left out, replaced: {', '.join(replaced)}")
                    typer.echo()
                elif name == "step" and data["name"] == "rewrite":
                    typer.echo(f"  Question: {data['detail']['standalone_question']}")
                    for n, text in enumerate(data["detail"]["search_queries"], 1):
                        typer.echo(f"  Search {n}: {text}")
                    typer.echo()
                elif name == "step" and data["name"] == "newest":
                    typer.echo(f"  {' '.join(data['detail']['facts'])}\n")
                elif name == "step" and data["name"] == "search" and pipeline in ("rerank", "full"):
                    typer.echo(f"  Short list: {len(data['detail']['found'])} paragraphs\n")
                elif name == "step" and data["name"] in ("search", "rerank"):
                    for hit in data["detail"]["found"]:
                        typer.echo(f"  {describe(hit)}")
                    typer.echo()
                elif name == "step" and data["name"] == "check":
                    problems = data["detail"]["problems"]
                    typer.echo(f"\n\n  Check: {'; '.join(problems) or 'passed'}", nl=False)
                elif name == "done":
                    if data["answer"] == UNCONFIRMED_TEXT:
                        typer.echo(f"\n\nDo not use the text above. {data['answer']}", nl=False)
                    typer.echo(f"\n\n{data['outcome']}, saved as run {data['run_id']}")
                    for source in data["citations"]:
                        typer.echo(
                            f"  {source['source']} = {source['document']}, page {source['page']}"
                        )

    if role not in ("technician", "manager"):
        raise typer.BadParameter("use technician or manager")
    try:
        run(work())
    except (ValueError, TimeoutError) as error:  # must not look like "no rules found"
        typer.secho(str(error), fg="red", err=True)
        raise typer.Exit(1) from None


def describe(hit: dict) -> str:
    """One line for one piece that the search found."""
    place = f"{hit['document']}, page {hit['page']}"
    if "similarity" in hit:
        return f"{hit['similarity']:.3f}  {place}"
    if "points" in hit:
        before = f"place {hit['place_before']:>2} before"
        return f"{hit['points']} points  ({before})  {place}, {hit['section'][:50]}"
    ranks = f"meaning {hit['by_meaning'] or '-':>2}, words {hit['by_words'] or '-':>2}"
    return f"{hit['score']:.4f}  ({ranks})  {place}, {hit['section'][:50]}"


@app.command()
def export_seed() -> None:
    """Save the loaded documents to seed/, with their chunks and vectors. No AI, so it is free."""

    async def work() -> dict[str, int]:
        async with await psycopg.AsyncConnection.connect(settings.database_url) as conn:
            return await write_seed(conn)

    try:
        counts = asyncio.run(work())
    except ValueError as error:
        typer.secho(str(error), fg="red", err=True)
        raise typer.Exit(1) from None
    for table, rows in counts.items():
        size = (SEED / f"{table}.csv.gz").stat().st_size
        typer.echo(f"  {table:<24}{rows:>6,} rows {size / 1024:>8,.0f} KB")
    typer.echo("Saved in seed/")


@app.command("load-seed")
def load() -> None:
    """Fill an empty database from seed/. Needs no API key and costs nothing."""

    async def work() -> tuple[str, dict[str, int]]:
        async with await psycopg.AsyncConnection.connect(
            settings.database_url, autocommit=True
        ) as conn:
            state = await compare_with_seed(conn)
            return state, await load_seed(conn) if state == "empty" else {}

    state, counts = asyncio.run(work())
    if state == "same":
        typer.echo("The documents from seed/ are already in the database. Nothing to do.")
        return
    if state == "other":
        typer.secho(
            "The database already has other documents. Nothing was changed.", fg="red", err=True
        )
        raise typer.Exit(1)
    for table, rows in counts.items():
        typer.echo(f"  {table:<24}{rows:>6,} rows")
    typer.echo("Loaded from seed/. Gemini was not asked.")


@app.command()
def save_answers() -> None:
    """Ask Gemini the 12 questions of the demo mode and save the answers. Costs about 15 cents."""

    async def work() -> list[dict]:
        answers = []
        async with await psycopg.AsyncConnection.connect(
            settings.database_url, autocommit=True
        ) as conn:
            for question in QUESTIONS:
                typer.echo(question.question)
                for pipeline in DEMO_PIPELINES:
                    saved = await record(conn, question, pipeline)
                    answers.append(saved)
                    done = saved["events"][-1]["data"]
                    codes = sorted({c["document"] for c in done["citations"]})
                    typer.echo(
                        f"  {pipeline:<6}{done['outcome']:<10}{saved['latency_ms'] / 1000:>5.1f} s"
                        f"  ${Decimal(saved['cost_usd']):.4f}  {', '.join(codes) or 'no source'}"
                    )
        return answers

    answers = asyncio.run(work())
    # Only now, so a problem in the middle keeps the old file.
    ANSWERS.write_text(json.dumps(answers, ensure_ascii=False, indent=1) + "\n")
    total = sum(Decimal(a["cost_usd"]) for a in answers)
    typer.echo(f"{len(answers)} answers for ${total:.2f}, saved in seed/{ANSWERS.name}")


@app.command("eval")
def evaluate(
    split: Annotated[str, typer.Option(help="dev, or test only at the end")] = "dev",
    pipeline: Annotated[str, typer.Option(help=f"One of: {', '.join(PIPELINES)}")] = "basic",
    fresh: Annotated[bool, typer.Option(help="Ask Gemini again. This costs money")] = False,
    repeat: Annotated[
        int, typer.Option(min=1, max=10, help="Ask each question so often and show the average")
    ] = 1,
) -> None:
    """Ask the test questions and show the score. Saved answers make a second run free."""
    # Imported here, so the app itself never loads the correct answers.
    from evals.run import run_all, table

    if split not in ("dev", "test"):
        raise typer.BadParameter("use dev or test")
    if pipeline not in PIPELINES:
        raise typer.BadParameter(f"use one of these: {', '.join(PIPELINES)}")
    if repeat > 1 and not fresh:
        raise typer.BadParameter("add --fresh, because a saved answer is the same every time")
    file = asyncio.run(run_all(pipeline, split, fresh, typer.echo, repeat))
    typer.echo(
        f"\n{table(json.loads(file.read_text()))}\n  Saved in {file.relative_to(Path.cwd())}"
    )


if __name__ == "__main__":
    app()
