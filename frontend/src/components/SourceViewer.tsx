"use client";

import { useMemo, useRef, useState } from "react";
import type { Box, Document, Role } from "@/lib/api";
import { joinBoxes, numbersIn } from "@/lib/boxes";
import type { Turn } from "@/lib/session";
import { lastStep } from "@/lib/steps";
import { useSpace } from "@/lib/useSpace";
import { LazyPdfPage } from "./LazyPdfPage";
import { PdfLink } from "./PdfLink";

type Props = { turn: Turn; source: number; role: Role; documents: Document[]; nameOf: (code: string) => string };

/** The original page with the used paragraph. Trust comes from here, so it stands next to the
 * answer and not behind a link. */
export function SourceViewer({ turn, source, role, documents, nameOf }: Props) {
  const citation = turn.citations[source];
  const [picked, setPicked] = useState<number | null>(null);
  const [marked, setMarked] = useState(false);
  const view = useRef<HTMLDivElement>(null);
  const { width } = useSpace(view);
  const numbers = useMemo(() => numbersIn(turn.answer).map(({ value }) => value), [turn.answer]);

  if (!citation) return <Searched turn={turn} role={role} documents={documents} nameOf={nameOf} />;

  const places = citation.boxes?.length
    ? citation.boxes
    : citation.bbox
      ? [{ page: citation.page, bbox: citation.bbox }]
      : [];
  const pages = [...new Set([citation.page, ...places.map((place) => place.page)])].sort((a, b) => a - b);
  const page = picked ?? citation.page;
  const boxes = joinBoxes(places, page);
  const [first] = boxes;
  // Large enough to read one column of the notice, but never wider than the view.
  const column = Math.max(166, first ? first[2] - first[0] : 520);
  const scale = Math.min(2.35, (width - 44) / column);
  const secret = documents.find((d) => d.id === citation.document_id)?.access_level === "manager";

  const goTo = (box: Box | undefined, mark: Box | undefined) => {
    setMarked(Boolean(mark));
    if (!box || !view.current) return;
    view.current.scrollLeft = box[0] * scale - (width < 500 ? 14 : 28);
    view.current.scrollTop = Math.max(box[1] * scale - 24, mark ? mark[1] * scale - 110 : 0);
  };

  let hint = "";
  if (marked) hint = "The numbers from the answer are marked.";
  else if (boxes.length) hint = "The used text is white.";

  return (
    <>
      <div>
        <h2>{turn.outcome === "answered" ? "The page that proves it" : "A page that may help"}</h2>
        <p>
          {hint} Scroll to read more.{" "}
          <PdfLink documentId={citation.document_id} page={page} role={role} secret={secret}>
            Open the PDF
          </PdfLink>
        </p>
        {pages.length > 1 && (
          <p className="pages">
            This text is on {pages.length} pages:
            {pages.map((n) => (
              <button key={n} className="link" aria-pressed={n === page} onClick={() => setPicked(n)}>
                Page {n}
              </button>
            ))}
          </p>
        )}
      </div>
      <div
        className="view"
        ref={view}
        tabIndex={0}
        role="region"
        aria-label={`Page ${page} of ${nameOf(citation.document)}. Scroll to read more.`}
      >
        {width > 0 && (
          <LazyPdfPage
            // The text of a new page must be measured again.
            key={page}
            documentId={citation.document_id}
            role={role}
            page={page}
            scale={scale}
            boxes={boxes}
            numbers={numbers}
            onReady={goTo}
          />
        )}
      </div>
    </>
  );
}

/** "No answer found" is never the end: the reader can look for it in the documents. */
function Searched({ turn, role, documents, nameOf }: Omit<Props, "source">) {
  const allowed = lastStep(turn.steps, "filter")?.allowed ?? [];
  const papers = documents.filter((document) => allowed.includes(document.doc_code));
  return (
    <>
      <div>
        <h2>These {allowed.length} documents were searched</h2>
        <p>
          They count for this airplane. The app found no answer in them, but you can open and read
          them.
        </p>
      </div>
      <ul className="papers">
        {papers.map((paper) => (
          <li key={paper.id}>
            <PdfLink documentId={paper.id} role={role} secret={paper.access_level === "manager"}>
              <b>{nameOf(paper.doc_code)}</b>
              <u>Open</u>
            </PdfLink>
          </li>
        ))}
      </ul>
    </>
  );
}
