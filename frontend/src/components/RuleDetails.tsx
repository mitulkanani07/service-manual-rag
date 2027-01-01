"use client";

import { useRef, useState } from "react";
import type { Notice, Role } from "@/lib/api";
import { joinBoxes } from "@/lib/boxes";
import { savedAbout, useDemo } from "@/lib/demo";
import { airplaneStore } from "@/lib/session";
import { questionAbout, shortOf } from "@/lib/text";
import { useSpace } from "@/lib/useSpace";
import { LazyPdfPage } from "./LazyPdfPage";
import { PdfLink } from "./PdfLink";
import { WhatChanged } from "./WhatChanged";

type Props = { notice: Notice; role: Role; onAsk: (question: string) => void };

export function RuleDetails({ notice, role, onAsk }: Props) {
  const [comparing, setComparing] = useState(false);
  const airplane = airplaneStore.useValue();
  const { ready, saved } = useDemo(role);
  const question = saved ? savedAbout(saved, airplane, notice.doc_code) : questionAbout(notice);
  const page = notice.rule_boxes?.[0]?.page ?? 1;
  return (
    <div className="sheet">
      <div>
        <p className="why">
          <b>Why:</b> {shortOf(notice).why}
        </p>
        {notice.only_if && (
          <>
            <h3>You have this part if</h3>
            <p>{notice.only_if}</p>
          </>
        )}
        <h3>All steps from the notice</h3>
        <ol className="steps">
          {notice.card.actions.map((action, i) => (
            <li key={i}>
              {action.do}
              <small>Deadline: {action.deadline}</small>
              {action.parts.length > 0 && <small>Parts: {action.parts.join(", ")}</small>}
            </li>
          ))}
        </ol>
        <div className="acts">
          {ready && question && (
            <button className="btn" onClick={() => onAsk(question)}>
              Ask about this
            </button>
          )}
          {notice.replaces && (
            <button
              className="link"
              aria-expanded={comparing}
              onClick={() => setComparing(!comparing)}
            >
              {comparing ? "Hide the old rule" : "What changed from the old rule?"}
            </button>
          )}
        </div>
      </div>
      <figure>
        <CutOut notice={notice} role={role} />
        <figcaption>
          The original text of notice {notice.doc_code}.{" "}
          <PdfLink documentId={notice.id} page={page} role={role}>
            Open the PDF, page {page}
          </PdfLink>
        </figcaption>
      </figure>
      {comparing && <WhatChanged code={notice.doc_code} role={role} />}
    </div>
  );
}

/** The paragraph of the main rule, cut out of the original page. */
function CutOut({ notice, role }: { notice: Notice; role: Role }) {
  const frame = useRef<HTMLDivElement>(null);
  const { width } = useSpace(frame);
  const places = notice.rule_boxes ?? [];
  const page = places[0]?.page ?? 1;
  const [left, top, right, bottom] = joinBoxes(places, page)[0] ?? [40, 40, 572, 400];
  const wide = right - left + 16;
  // A long paragraph goes on in the PDF, one click away.
  const high = Math.min(bottom - top + 4, wide * 1.9);
  const scale = width / wide;
  return (
    <div className="crop" ref={frame} style={{ aspectRatio: `${wide} / ${high}` }}>
      {width > 0 && (
        <div style={{ position: "absolute", left: (8 - left) * scale, top: (1 - top) * scale }}>
          <LazyPdfPage documentId={notice.id} role={role} page={page} scale={scale} />
        </div>
      )}
    </div>
  );
}
