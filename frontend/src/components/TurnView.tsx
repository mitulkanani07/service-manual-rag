"use client";

import Link from "next/link";
import type { Notice } from "@/lib/api";
import type { Turn } from "@/lib/session";
import { lastStep } from "@/lib/steps";
import { day } from "@/lib/text";
import { AnswerText, letter } from "./AnswerText";
import { CompareBasic } from "./CompareBasic";
import { Feedback } from "./Feedback";
import { NextQuestions } from "./NextQuestions";
import { Remark } from "./Remark";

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

/** One question with its answer. The last one is as high as the window, so it can start at the top. */
export const TURN =
  "grid content-start gap-5 border-ink pt-7 pr-[clamp(20px,3.4vw,56px)] pb-7.5 pl-pad not-first:border-t-2 not-first:last:min-h-[calc(100vh-84px)] max-tablet:px-pad max-tablet:not-first:last:min-h-0";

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
    <article className={TURN}>
      <div>
        <Title className="text-question">{turn.question}</Title>
        {meant && plain(meant) !== plain(turn.question) && (
          <p className="mt-2 text-md text-quiet">Understood as: {meant}</p>
        )}
      </div>

      <AnswerText text={turn.answer} citations={citations} now={now} onSource={onSource} />

      {[...conditions].map(([code, condition]) => (
        <Remark key={code} title={`${paperOf(code)} counts only if you have this part.`}>
          {condition}
        </Remark>
      ))}

      <div className="grid justify-items-start gap-2">
        <p>{sourcesTitle(answered, citations.length)}</p>
        {citations.map((citation, i) => (
          <button
            key={citation.source}
            className={sourceLook(now === i)}
            data-proof={now === i ? "source" : undefined}
            aria-pressed={now === i}
            onClick={() => onSource(i)}
          >
            {citations.length > 1 && `${letter(i)}: `}
            {paperOf(citation.document)}, page {citation.page}
          </button>
        ))}
        {!citations.length && (
          <button className={sourceLook(now === 0)} onClick={() => onSource(0)}>
            Show what was searched
          </button>
        )}
      </div>

      {newer.map((notice) => (
        <Remark key={notice.doc_code} title="Be careful with the old notice.">
          Notice {notice.replaces?.join(" and ")} was replaced by notice {notice.doc_code} on{" "}
          {day(notice.effective_on)}. It was not used for this answer.
        </Remark>
      ))}

      <div className="flex flex-wrap items-center gap-x-6.5">
        <Link className="link" href={`/runs/${turn.runId}`}>
          How was this answer made?
        </Link>
        <CompareBasic turn={turn} earlier={earlier} nameOf={nameOf} />
        <Feedback runId={turn.runId} />
      </div>

      <NextQuestions title="Ask more" list={more} onAsk={onAsk} />
    </article>
  );
}

const sourceLook = (now: boolean) =>
  `min-h-11 rounded-sm px-3.5 py-1 font-bold ${now ? "bg-ink text-paper" : "bg-field hover:bg-field-dark"}`;

function sourcesTitle(answered: boolean, count: number) {
  if (!count) return "Try other words, or the name of the part.";
  if (!answered) return "These pages may help:";
  return count > 1 ? "This is written in these places:" : "This is written here:";
}
