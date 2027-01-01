"use client";

import Link from "next/link";
import { type Document, type Found, type Run, type Step, useApi } from "@/lib/api";
import { roleStore } from "@/lib/session";
import { lastStep, titleOf } from "@/lib/steps";
import { count, day, seconds, sentence, shortOf } from "@/lib/text";
import { AnswerText } from "./AnswerText";

/** Under the hood: every step of one answer, with its time, its points and its price. */
export function RunView({ id }: { id: string }) {
  const role = roleStore.useValue();
  const { data: run, error, reload } = useApi<Run>(`/api/runs/${encodeURIComponent(id)}`, role);
  const documents = useApi<Document[]>("/api/documents", role).data ?? [];

  if (error) {
    return (
      <section className="labhead" role="alert">
        <h1>This answer could not be opened.</h1>
        <p>
          {error} {/* The API does not say if an answer is missing or private. */}
          {role === "technician" && error === "Not found." && "Only a manager can see the answers for a manager. "}
          <button className="link" onClick={reload}>
            Try again
          </button>{" "}
          or <Link href="/ask">ask a question</Link>.
        </p>
      </section>
    );
  }
  if (!run) {
    return (
      <p className="labhead" role="status">
        Loading the steps of this answer
      </p>
    );
  }
  return (
    <>
      <section className="labhead">
        <Link className="link" href="/ask">
          Back to the answer
        </Link>
        <h1>{run.question}</h1>
        <p>
          Asked for a Cessna {run.model}, serial number {run.serial}, on {day(run.created_at)}.
          Answered in {seconds(run.latency_ms)} for ${Number(run.cost_usd).toFixed(4)}.
          {run.trace.replay && " This is a saved answer, so showing it cost nothing."}
        </p>
      </section>
      <div className="run">
        <Steps run={run} />
        <Pieces run={run} />
        <LeftOut run={run} documents={documents} />
        <section>
          <h2>The answer</h2>
          <AnswerText text={run.answer} />
          <p className="quiet">
            Gemini read {run.input_tokens.toLocaleString("en-US")} tokens and wrote{" "}
            {run.output_tokens.toLocaleString("en-US")} (a token is about 4 letters). That cost $
            {Number(run.cost_usd).toFixed(4)}.
          </p>
        </section>
      </div>
    </>
  );
}

/** The bars start where the step before ended, so the longest wait is easy to see. */
function Steps({ run }: { run: Run }) {
  const { steps } = run.trace;
  const total = steps.reduce((sum, step) => sum + step.ms, 0) || 1;
  const starts = steps.map((_, i) => steps.slice(0, i).reduce((sum, step) => sum + step.ms, 0));
  return (
    <section>
      <h2>{count(steps.length, "step")}, one after another</h2>
      <ol className="trace">
        {steps.map((step, i) => {
          const again = steps.slice(0, i).some((earlier) => earlier.name === step.name);
          return (
            <li key={i}>
              <h3>
                {titleOf(step.name)}
                {again && ", second try"}
              </h3>
              <p>{explain(step)}</p>
              <div className="bar" aria-hidden="true">
                <i
                  style={{
                    left: `${(100 * starts[i]) / total}%`,
                    width: `max(3px, ${(100 * step.ms) / total}%)`,
                  }}
                />
              </div>
              <b>{seconds(step.ms)}</b>
            </li>
          );
        })}
      </ol>
    </section>
  );
}

function explain({ name, detail }: Step): string {
  const found = detail.found?.length ?? 0;
  switch (name) {
    case "filter": {
      const old = detail.replaced?.length ?? 0;
      const left = old
        ? ` ${count(old, "old notice")} left out, because a newer notice replaced ${old === 1 ? "it" : "them"}.`
        : "";
      return `${count(detail.allowed?.length ?? 0, "document")} for this airplane and this reader.${left}`;
    }
    case "newest":
      return "The question named an old notice, so the search used the number of the new one.";
    case "rewrite":
      return `Understood as: ${detail.standalone_question} Searched for: ${detail.search_queries?.join(" / ")}`;
    case "embed":
      return "The question became a list of 768 numbers. Texts with a similar meaning have similar numbers.";
    case "search":
      return `${count(found, "piece")} of text found.`;
    case "rerank":
      return `Gemini read them and gave 0 to 3 points. The best ${found} were kept.`;
    case "answer":
      return "Gemini wrote the answer only from these pieces, never from general knowledge.";
    case "check":
      return detail.problems?.length
        ? `The answer was not shown. Reason: ${detail.problems.join("; ")}.`
        : "Every number in the answer is also in the source.";
    default:
      return "";
  }
}

/** Where each piece of text stood before and after sorting. */
function Pieces({ run }: { run: Run }) {
  const { steps } = run.trace;
  const searched = lastStep(steps, "search")?.found ?? [];
  const sorted = lastStep(steps, "rerank")?.found;
  const used = new Set(run.citations.map((citation) => citation.chunk_id));
  if (!searched.length) return null;
  const basic = searched[0].similarity !== undefined;
  const best = sorted ?? searched.slice(0, 5);
  const others = searched.filter((piece) => !best.some((b) => b.chunk_id === piece.chunk_id));
  const table = (pieces: Found[], from: number) => (
    <table className="pieces">
      <thead>
        <tr>
          <th scope="col">Place</th>
          <th scope="col">Piece of text</th>
          {basic ? (
            <th scope="col">Similarity</th>
          ) : (
            <>
              <th scope="col">By meaning</th>
              <th scope="col">By words</th>
              <th scope="col">Both together</th>
              {sorted && <th scope="col">Points</th>}
            </>
          )}
        </tr>
      </thead>
      <tbody>
        {pieces.map((piece, i) => (
          <tr key={piece.chunk_id}>
            <td data-name="Place">{from + i}</td>
            <th scope="row">
              {piece.document}, {piece.section || `page ${piece.page}`}
              {used.has(piece.chunk_id) && <small>The answer names this as its source</small>}
            </th>
            {basic ? (
              <td data-name="Similarity">{piece.similarity?.toFixed(2)}</td>
            ) : (
              <>
                <td data-name="By meaning">{piece.by_meaning ?? "not found"}</td>
                <td data-name="By words">{piece.by_words ?? "not found"}</td>
                <td data-name="Both together">
                  {piece.place_before ?? searched.findIndex((s) => s.chunk_id === piece.chunk_id) + 1}
                </td>
                {sorted && <td data-name="Points">{piece.points ?? "less"}</td>}
              </>
            )}
          </tr>
        ))}
      </tbody>
    </table>
  );
  return (
    <section>
      <h2>Which text was found</h2>
      <p className="quiet">
        {basic
          ? "This simple system only compares the meaning."
          : "The numbers are places in a list, so 1 is the best. The app searches by meaning and by exact words, and puts both lists together."}
        {sorted && " Then Gemini reads the pieces and gives points."}
      </p>
      {table(best, 1)}
      {others.length > 0 && (
        <details>
          <summary className="link">Show {count(others.length, "piece")} that were not used</summary>
          {table(others, best.length + 1)}
        </details>
      )}
    </section>
  );
}

/** Documents that the search did not look at, each with its reason. */
function LeftOut({ run, documents }: { run: Run; documents: Document[] }) {
  const filter = lastStep(run.trace.steps, "filter");
  if (!filter) return null;
  const replaced = filter.replaced ?? [];
  const rows = documents
    .filter((d) => d.ingest_status === "ready" && !filter.allowed?.includes(d.doc_code))
    .map((d) => ({
      code: d.doc_code,
      name: d.card ? shortOf({ ...d, card: d.card }).name : sentence(d.title),
      old: replaced.includes(d.doc_code),
      reason: replaced.includes(d.doc_code)
        ? `Notice ${d.replaced_by} replaced it`
        : "For another model or serial number",
    }))
    .sort((a, b) => Number(b.old) - Number(a.old) || b.code.localeCompare(a.code));
  if (!rows.length) return null;
  return (
    <section>
      <h2>{count(rows.length, "document")} left out</h2>
      <p className="quiet">The database decides this before the search starts. No AI is used here.</p>
      <ul className="left-out">
        {rows.map((row) => (
          <li key={row.code}>
            <b>{row.name}</b>
            <span>Notice {row.code}</span>
            <span>{row.reason}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}
