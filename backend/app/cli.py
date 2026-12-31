"""All commands. Run them from the backend folder: uv run python -m app.cli --help"""

import asyncio
import json
from collections.abc import Coroutine
from decimal import Decimal
from pathlib import Path
from typing import Annotated

import psycopg
import typer
from psycopg.rows import dict_row

from app.config import settings
from app.costs import cost_usd
from app.ingest import ingest_file
from app.pipeline import PIPELINES, Ask, run_pipeline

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
            settings.database_url, autocommit=True, row_factory=dict_row
        ) as conn:
            documents = await (
                await conn.execute(
                    """SELECT d.*,
                           (SELECT array_agg(concat_ws(' ', coalesce(a.model, 'every model'),
                                   CASE WHEN a.serial_from IS NULL THEN 'all serial numbers'
                                        ELSE a.serial_prefix || a.serial_from || ' to '
                                             || a.serial_prefix || a.serial_to END,
                                   '| only if: ' || a.only_if) ORDER BY a.id)
                            FROM document_applicability a WHERE a.document_id = d.id) AS airplanes,
                           (SELECT array_agg(s.old_doc_code || ' (' || s.review_status || '): '
                                   || s.summary)
                            FROM supersessions s WHERE s.new_document_id = d.id) AS links
                       FROM documents d
                       WHERE d.ingest_status = 'needs_review'
                         AND (%(codes)s::text[] IS NULL OR d.doc_code = ANY(%(codes)s))
                       ORDER BY d.doc_code""",
                    {"codes": codes or None},
                )
            ).fetchall()
            if not documents:
                typer.echo("No document waits for review.")
            for doc in documents:
                show(doc)
                if approve or typer.confirm("Is this correct?"):
                    new = ("ready", None)
                else:
                    new = ("failed", "rejected in the review")
                await conn.execute(
                    "UPDATE documents SET ingest_status = %s, ingest_error = %s WHERE id = %s",
                    (*new, doc["id"]),
                )
                typer.secho(f"{doc['doc_code']} is now {new[0]}\n", bold=True)

    run(work())


def show(doc: dict) -> None:
    typer.secho(f"{doc['doc_code']}  {doc['title']}", bold=True)
    typer.echo(f"  {doc['doc_type']}, readers: {doc['access_level']}, {doc['file_path']}")
    typer.echo(f"  published {doc['published_on']}, counts from {doc['effective_on']}")
    for name in ("airplanes", "links"):
        for line in doc[name] or []:
            typer.echo(f"  {name[:-1]}: {line}")
    if card := doc["card"]:
        typer.echo(f"  danger: {card['danger']}")
        for action in card["actions"]:
            parts = f" Parts: {', '.join(action['parts'])}" if action["parts"] else ""
            typer.echo(
                f"  - {action['section_ref']} {action['do']} When: {action['deadline']}{parts}"
            )
    for problem in (doc["ingest_error"] or "").splitlines():
        typer.secho(f"  check: {problem}", fg="red")


@app.command()
def ask(
    question: str,
    model: Annotated[str, typer.Option(help="Airplane model, such as 172R")],
    serial: Annotated[str, typer.Option(help="Serial number, such as 17280500")],
    pipeline: Annotated[str, typer.Option(help="basic or hybrid")] = "basic",
    top_k: Annotated[int, typer.Option(help="How many pieces of text Gemini may read")] = 5,
    role: Annotated[str, typer.Option(help="technician or manager")] = "technician",
) -> None:
    """Ask one question. Shows the pieces that were found, then the answer."""

    async def work() -> None:
        async with await psycopg.AsyncConnection.connect(
            settings.database_url, autocommit=True
        ) as conn:
            request = Ask(question, model.upper(), serial.upper(), pipeline, top_k)
            async for name, data in run_pipeline(conn, request, role):
                if name == "token":
                    typer.echo(data["text"], nl=False)
                elif name == "step" and data["name"] == "filter":
                    allowed = data["detail"]["allowed"]
                    typer.echo(f"  Documents for this airplane: {', '.join(allowed) or 'none'}\n")
                elif name == "step" and data["name"] == "search":
                    for hit in data["detail"]["found"]:
                        typer.echo(f"  {describe(hit)}")
                    typer.echo()
                elif name == "done":
                    typer.echo(f"\n\n{data['outcome']}, saved as run {data['run_id']}")
                    for source in data["citations"]:
                        typer.echo(
                            f"  {source['source']} = {source['document']}, page {source['page']}"
                        )

    if role not in ("technician", "manager"):
        raise typer.BadParameter("use technician or manager")
    try:
        run(work())
    except ValueError as error:  # a wrong serial number must not look like "no rules found"
        typer.secho(str(error), fg="red", err=True)
        raise typer.Exit(1) from None


def describe(hit: dict) -> str:
    """One line for one piece that the search found."""
    place = f"{hit['document']}, page {hit['page']}"
    if "similarity" in hit:
        return f"{hit['similarity']:.3f}  {place}"
    ranks = f"meaning {hit['by_meaning'] or '-':>2}, words {hit['by_words'] or '-':>2}"
    return f"{hit['score']:.4f}  ({ranks})  {place}, {hit['section'][:50]}"


@app.command("eval")
def evaluate(
    split: Annotated[str, typer.Option(help="dev, or test only at the end")] = "dev",
    pipeline: Annotated[str, typer.Option(help="basic or hybrid")] = "basic",
    fresh: Annotated[bool, typer.Option(help="Ask Gemini again. This costs money")] = False,
) -> None:
    """Ask the test questions and show the score. Saved answers make a second run free."""
    # Imported here, so the app itself never loads the correct answers.
    from evals.run import run_all, table

    if split not in ("dev", "test"):
        raise typer.BadParameter("use dev or test")
    if pipeline not in PIPELINES:
        raise typer.BadParameter(f"use one of these: {', '.join(PIPELINES)}")
    file = asyncio.run(run_all(pipeline, split, fresh, typer.echo))
    typer.echo(
        f"\n{table(json.loads(file.read_text()))}\n  Saved in {file.relative_to(Path.cwd())}"
    )


if __name__ == "__main__":
    app()
