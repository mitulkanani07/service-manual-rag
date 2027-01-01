"use client";

import { type Document, type Link as Replacement, type Role, useApi } from "@/lib/api";
import { useDemo } from "@/lib/demo";
import { roleStore } from "@/lib/session";
import { count, sentence, shortOf } from "@/lib/text";
import { DeleteDocument, ReviewDocument, ReviewLink, Upload } from "./ManagerTools";
import { PdfLink } from "./PdfLink";
import { RoleSwitch } from "./RoleSwitch";

export function DocumentsView() {
  const role = roleStore.useValue();
  const manager = role === "manager";
  const { data, error, reload } = useApi<Document[]>("/api/documents", role);
  const { ready: known, saved } = useDemo(role);
  const mayChange = manager && known && !saved;
  const links = useApi<Replacement[]>(manager ? "/api/supersessions" : null, role);
  const changed = () => {
    reload();
    links.reload();
  };

  const documents = (data ?? []).toSorted((a, b) => b.effective_on.localeCompare(a.effective_on));
  const ready = documents.filter((d) => d.ingest_status === "ready");
  const waiting = documents.filter((d) => d.ingest_status === "needs_review");
  const rejected = documents.filter((d) => d.ingest_status === "failed");
  const notices = ready.filter((d) => d.doc_type === "directive");
  const current = notices.filter((d) => !d.replaced_by);
  const row = (document: Document, third: string[]) => (
    <Row
      key={document.id}
      document={document}
      others={current}
      mayChange={mayChange}
      third={third}
      role={role}
      onChange={changed}
    />
  );

  let title = "Loading the documents";
  if (error) title = "The documents could not be loaded.";
  else if (data) title = count(ready.length, "document");

  return (
    <main>
      <section className="-mt-px flex flex-wrap items-end justify-between gap-x-10 gap-y-4.5 bg-field px-pad pt-6.5 pb-8.5">
        <div>
          <h1>{title}</h1>
          {error ? (
            <p className="mt-3 max-w-[36em] text-xl" role="alert">
              {error}{" "}
              <button className="link" onClick={reload}>
                Try again
              </button>
            </p>
          ) : (
            <p className="mt-3 max-w-[36em] text-xl">
              Every answer comes from these papers. Click one to read the original PDF.
            </p>
          )}
        </div>
        <RoleSwitch title="Show what this person may read" />
      </section>

      <div className="px-pad pt-8.5 pb-18">
        {mayChange && data && <Upload role={role} onChange={changed} />}
        {manager && saved && (
          <section className="not-first:mt-11">
            <h2>Papers cannot be added in this demo.</h2>
            <p className="mt-1">Gemini reads each new paper, and that needs a Gemini API key.</p>
          </section>
        )}

        {manager && (waiting.length > 0 || (links.data?.length ?? 0) > 0) && (
          <section className="not-first:mt-11">
            <h2>Waiting for your decision</h2>
            <p className="mt-1 text-md text-quiet">
              Gemini read these papers. The app does not use them until a person says that
              everything is correct.
            </p>
            {waiting.map((document) => (
              <ReviewDocument key={document.id} document={document} role={role} onChange={changed} />
            ))}
            {links.data?.map((link) => (
              <ReviewLink key={link.id} link={link} role={role} onChange={changed} />
            ))}
          </section>
        )}

        <Group
          title="Safety notices that count today"
          text="The app uses these to answer."
          rows={current.map((d) => row(d, [`Notice ${d.doc_code}`]))}
        />
        <Group
          title="Old notices that were replaced"
          text="The app never uses these for an answer. They are here so you can compare."
          rows={notices
            .filter((d) => d.replaced_by)
            .map((d) => row(d, [`Notice ${d.doc_code}`, `Replaced by ${d.replaced_by}`]))}
        />
        <Group
          title="Workshop papers"
          text={
            manager
              ? "Made up for this demo. Only a manager can see the prices."
              : "Made up for this demo. A manager sees one more paper here."
          }
          rows={ready
            .filter((d) => d.doc_type !== "directive")
            .map((d) => row(d, [d.access_level === "manager" ? "Only for managers" : "For everyone"]))}
        />
        {manager && (
          <Group
            title="Rejected"
            text="A person found a mistake in these. The app does not use them."
            rows={rejected.map((d) => row(d, [d.doc_code]))}
          />
        )}
      </div>
    </main>
  );
}

function Group({ title, text, rows }: { title: string; text: string; rows: React.ReactNode[] }) {
  if (!rows.length) return null;
  return (
    <section className="not-first:mt-11">
      <h2>{title}</h2>
      <p className="mt-1 text-md text-quiet">{text}</p>
      <ul className="mt-3.5 border-b-2 border-ink">{rows}</ul>
    </section>
  );
}

const nameOf = (document: Document) =>
  document.card ? shortOf({ ...document, card: document.card }).name : sentence(document.title);

type RowProps = {
  document: Document;
  others: Document[];
  mayChange: boolean;
  third: string[];
  role: Role;
  onChange: () => void;
};

function Row({ document, others, mayChange, third, role, onChange }: RowProps) {
  const name = nameOf(document);
  const title = sentence(document.title);
  // Three notices are about the same fuel pipe. Only the serial numbers tell them apart.
  const twins = others.includes(document) && others.filter((d) => nameOf(d) === name).length > 1;
  const serials = twins ? serialsOf(document) : [];
  return (
    <li
      className={`border-t-2 border-ink ${mayChange ? "grid grid-cols-[minmax(0,1fr)_62px] items-start gap-x-6.5" : ""}`}
    >
      <PdfLink
        className="grid grid-cols-[minmax(0,1.7fr)_minmax(0,1.3fr)_minmax(0,1.1fr)_110px] items-baseline gap-x-6 gap-y-0.5 py-3.75 no-underline hover:bg-tint hover:shadow-row max-tablet:grid-cols-[minmax(0,1fr)_auto]"
        documentId={document.id}
        role={role}
        secret={document.access_level === "manager"}
      >
        <span>
          <b className={document.replaced_by ? "font-normal" : ""}>{name}</b>
          {title.toLowerCase() !== name.toLowerCase() && <small className="text-quiet">{title}</small>}
        </span>
        <span className="text-md text-quiet max-tablet:col-1">
          {serials.length > 0
            ? serials.map((text) => (
                <span className="block whitespace-nowrap" key={text}>
                  {text}
                </span>
              ))
            : airplanesOf(document)}
        </span>
        <span className="text-md text-quiet max-tablet:col-1">
          {third.map((text) => (
            <span className="block whitespace-nowrap" key={text}>
              {text}
            </span>
          ))}
        </span>
        <u className="text-right max-tablet:col-2 max-tablet:row-1">Open PDF</u>
      </PdfLink>
      {mayChange && <DeleteDocument document={document} role={role} onChange={onChange} />}
    </li>
  );
}

function airplanesOf(document: Document) {
  const models = [...new Set(document.airplanes?.map((line) => line.split(" ")[0]))];
  if (!models.length || models[0] === "every") return "Every airplane";
  if (models.length > 3) {
    return `Cessna ${models.slice(0, 2).join(", ")} and ${models.length - 2} more models`;
  }
  return `Cessna ${models.join(" and ")}`;
}

/** ["172R 17280001 to 17281187", ...] -> ["172R from 17280001 to 17281618"] */
function serialsOf(document: Document) {
  const ranges = new Map<string, { prefix: string; low: number; high: number }>();
  for (const line of document.airplanes ?? []) {
    const match = line.match(/^(172[RS]) (\D*?|172S)(\d+) to \2(\d+)/);
    if (!match) continue;
    const [, model, prefix, low, high] = match;
    const known = ranges.get(model);
    ranges.set(model, {
      prefix,
      low: Math.min(known?.low ?? Infinity, Number(low)),
      high: Math.max(known?.high ?? 0, Number(high)),
    });
  }
  return [...ranges].map(
    ([model, { prefix, low, high }]) => `${model} from ${prefix}${low} to ${prefix}${high}`,
  );
}
