"use client";

import Link from "next/link";
import type { Notice } from "@/lib/api";
import type { Turn } from "@/lib/session";
import { lastStep } from "@/lib/steps";
import { day } from "@/lib/text";
import { AnswerText, letter } from "./AnswerText";
import { CompareBasic } from "./CompareBasic";
import { Feedback } from "./Feedback";

type Props = {
  turn: Turn;
  earlier: Turn[];
  notices: Notice[];
  nameOf: (code: string) => string;
  /** The source that is open on the right, if it belongs to this answer. */
  now?: number;
  onSource: (index: number) => void;
  /** Questions that fit after this answer. */
  more: string[];
  onAsk: (question: string) => void;
};

const plain = (text: string) => text.toLowerCase().replace(/[^a-z0-9]/g, "");

export function TurnView(props: Props) {
  const { turn, earlier, notices, nameOf, now, onSource, more, onAsk } = props;
  const { citations, steps } = turn;
  const answered = turn.outcome === "answered";
  const Title = earlier.length ? "h2" : "h1";
  const meant = earlier.length ? lastStep(steps, "rewrite")?.standalone_question : undefined;
  const conditions = new Map(citations.flatMap((c) => (c.condition ? [[c.document, c.condition]] : [])));
  const told = new Set(earlier.flatMap((t) => t.citations.map((c) => c.document)));
  const newer = notices.filter(
    (n) =>
      answered &&
      n.replaces &&
      !told.has(n.doc_code) &&
      citations.some((c) => c.document === n.doc_code),
  );

  const paperOf = (code: string) => (code.startsWith("SHOP") ? nameOf(code) : `Notice ${code}`);

  return (
    <article className="turn">
      <div>
        <Title>{turn.question}</Title>
        {meant && plain(meant) !== plain(turn.question) && (
          <p className="quiet">Understood as: {meant}</p>
        )}
      </div>

      <AnswerText text={turn.answer} citations={citations} now={now} onSource={onSource} />

      {[...conditions].map(([code, condition]) => (
        <div className="older" key={code}>
          <b>{paperOf(code)} counts only if you have this part.</b>
          <p>{condition}</p>
        </div>
      ))}

      <div className="srcs">
        <p>{sourcesTitle(answered, citations.length)}</p>
        {citations.map((citation, i) => (
          <button
            key={citation.source}
            className={`src ${now === i ? "now" : ""}`}
            aria-pressed={now === i}
            onClick={() => onSource(i)}
          >
            {citations.length > 1 && `${letter(i)}: `}
            {paperOf(citation.document)}, page {citation.page}
          </button>
        ))}
        {!citations.length && (
          <button className={`src ${now === 0 ? "now" : ""}`} onClick={() => onSource(0)}>
            Show what was searched
          </button>
        )}
      </div>

      {newer.map((notice) => (
        <div className="older" key={notice.doc_code}>
          <b>Be careful with the old notice.</b>
          <p>
            Notice {notice.replaces?.join(" and ")} was replaced by notice {notice.doc_code} on{" "}
            {day(notice.effective_on)}. It was not used for this answer.
          </p>
        </div>
      ))}

      <div className="after">
        <Link className="link" href={`/runs/${turn.runId}`}>
          How was this answer made?
        </Link>
        <CompareBasic turn={turn} earlier={earlier} nameOf={nameOf} />
        <Feedback runId={turn.runId} />
      </div>

      {more.length > 0 && (
        <div>
          <h3>Ask more about this</h3>
          <ul className="tries small">
            {more.map((question) => (
              <li key={question}>
                <button onClick={() => onAsk(question)}>{question}</button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </article>
  );
}

function sourcesTitle(answered: boolean, count: number) {
  if (!count) return "Try other words, or the name of the part.";
  if (!answered) return "These pages may help:";
  return count > 1 ? "This is written in these places:" : "This is written here:";
}
