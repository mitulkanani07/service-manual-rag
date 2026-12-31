"use client";

import { type FormEvent, type ReactNode, useState } from "react";
import { call, type Document, type Link as Replacement, type Role, sendJson } from "@/lib/api";
import { day, sentence } from "@/lib/text";
import { PdfLink } from "./PdfLink";

type Common = { role: Role; onChange: () => void };

/** Runs one change. While it runs, its buttons are off. Its error stays on the screen. */
function useAction(onChange: () => void) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const run = async (work: () => Promise<unknown>) => {
    setBusy(true);
    setError("");
    try {
      await work();
      onChange();
    } catch (problem) {
      setError((problem as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return { busy, error, run };
}

export function Upload({ role, onChange }: Common) {
  const { busy, error, run } = useAction(onChange);
  const [message, setMessage] = useState("");

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    setMessage("");
    void run(async () => {
      const response = await call("/api/documents", role, { method: "POST", body: new FormData(form) });
      const result: { doc_code: string; already_loaded: boolean } = await response.json();
      form.reset();
      setMessage(
        result.already_loaded
          ? `This file is already in the list: ${result.doc_code}.`
          : `${result.doc_code} was read. Please check it below.`,
      );
    });
  };

  return (
    <section>
      <h2>Add a document</h2>
      <p className="quiet">
        A newer file with the same number takes the place of the old one. Gemini reads the file.
        This takes up to a minute and costs a few cents.
      </p>
      <form className="upload" onSubmit={submit}>
        <label>
          PDF, at most 20 MB
          <input type="file" name="file" accept="application/pdf" required disabled={busy} />
        </label>
        <label>
          Who may read it?
          <select name="access_level" defaultValue="technician" disabled={busy}>
            <option value="technician">Everyone</option>
            <option value="manager">Only managers</option>
          </select>
        </label>
        <button className="btn" disabled={busy}>
          {busy ? "Gemini is reading it" : "Add document"}
        </button>
      </form>
      <p role="status">{message}</p>
      <Problem text={error} />
    </section>
  );
}

export function DeleteDocument({ document, role, onChange }: Common & { document: Document }) {
  const [asking, setAsking] = useState(false);
  if (asking) {
    return (
      <DeleteQuestion
        document={document}
        role={role}
        onChange={onChange}
        onClose={() => setAsking(false)}
      />
    );
  }
  return (
    <button className="link remove" onClick={() => setAsking(true)}>
      Delete<span className="hidden-text"> {document.doc_code}</span>
    </button>
  );
}

type QuestionProps = Common & { document: Document; onClose: () => void };

function DeleteQuestion({ document, role, onChange, onClose }: QuestionProps) {
  const { busy, error, run } = useAction(onChange);
  const remove = () =>
    run(() => call(`/api/documents/${document.id}`, role, { method: "DELETE" }));
  return (
    <div className="question" role="group" aria-label={`Delete ${document.doc_code}`}>
      <p>Delete {document.doc_code} with all its text? This cannot be undone.</p>
      <button className="btn" disabled={busy} onClick={remove}>
        Delete it
      </button>
      <button className="link" autoFocus onClick={onClose}>
        Keep it
      </button>
      <Problem text={error} />
    </div>
  );
}

/** Everything that Gemini read, next to a link to the original. */
export function ReviewDocument({ document, role, onChange }: Common & { document: Document }) {
  const { card } = document;
  const url = `/api/documents/${document.id}`;
  return (
    <article className="review">
      <h3>
        {document.doc_code}: {sentence(document.title)}
      </h3>
      <Problems lines={document.ingest_error?.split("\n") ?? []} />
      <dl>
        <Fact name="Counts from">{day(document.effective_on)}</Fact>
        <Fact name="Readers">
          {document.access_level === "manager" ? "Only managers" : "Everyone"}
        </Fact>
        <Fact name="Airplanes">
          <ul>{document.airplanes?.map((line) => <li key={line}>{line}</li>)}</ul>
        </Fact>
        {card?.short && (
          <Fact name="Short text">
            <b>{card.short.name}.</b> {card.short.todo} {card.short.how_often}. Why:{" "}
            {card.short.why}
          </Fact>
        )}
        {card && (
          <Fact name="All steps">
            <ol>
              {card.actions.map((action, i) => (
                <li key={i}>
                  {action.section_ref} {action.do} <small>Deadline: {action.deadline}</small>
                </li>
              ))}
            </ol>
          </Fact>
        )}
      </dl>
      <Decide url={url} role={role} onChange={onChange} yes="Everything is correct">
        <PdfLink
          className="link"
          documentId={document.id}
          role={role}
          secret={document.access_level === "manager"}
        >
          Compare with the PDF
        </PdfLink>
      </Decide>
    </article>
  );
}

export function ReviewLink({ link, role, onChange }: Common & { link: Replacement }) {
  return (
    <article className="review">
      <h3>
        Does notice {link.new_code} replace notice {link.old_code}?
      </h3>
      <Problems lines={link.problems} />
      <dl>
        <Fact name="Topic">{sentence(link.title)}</Fact>
        <Fact name="The new notice says">
          {link.proof ? <q>{link.proof}</q> : "Nothing about the old notice was found."}
        </Fact>
        <Fact name="What changed">{link.summary}</Fact>
        <Fact name="Dates">
          Old: {link.old_effective_on ? day(link.old_effective_on) : "not in this demo"}. New:{" "}
          {day(link.effective_on)}.
        </Fact>
      </dl>
      <Decide
        url={`/api/supersessions/${link.id}`}
        role={role}
        onChange={onChange}
        yes="Yes, it replaces it"
        // The backend refuses it too. One wrong link would hide a rule in every answer.
        blocked={link.problems.length > 0}
      />
    </article>
  );
}

type DecideProps = Common & { url: string; yes: string; blocked?: boolean; children?: ReactNode };

function Decide({ url, role, onChange, yes, blocked, children }: DecideProps) {
  const { busy, error, run } = useAction(onChange);
  const decide = (decision: "approve" | "reject") =>
    run(() => sendJson(url, role, "PATCH", { decision }));
  return (
    <div className="acts">
      <button className="btn" disabled={busy || blocked} onClick={() => decide("approve")}>
        {yes}
      </button>
      <button className="link" disabled={busy} onClick={() => decide("reject")}>
        Reject
      </button>
      {children}
      <Problem text={error} />
    </div>
  );
}

function Fact({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div>
      <dt>{name}</dt>
      <dd>{children}</dd>
    </div>
  );
}

const Problem = ({ text }: { text: string }) =>
  text ? (
    <p className="bad" role="alert">
      {text}
    </p>
  ) : null;

function Problems({ lines }: { lines: string[] }) {
  if (!lines.length) return null;
  return (
    <div className="bad">
      Please look at this first:
      <ul>
        {lines.map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ul>
    </div>
  );
}
