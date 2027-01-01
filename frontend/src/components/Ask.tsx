"use client";

import { type FormEvent, useEffect, useRef, useState } from "react";
import { type Document, type NoticeList, useApi } from "@/lib/api";
import { chooseAirplane, newConversation, send } from "@/lib/conversation";
import { NOT_SAVED, type Saved, savedElsewhere, savedNext, useDemo } from "@/lib/demo";
import { examplesFor, followUps, MANAGER_QUESTION } from "@/lib/examples";
import { scrollTo } from "@/lib/scroll";
import { airplaneStore, type Live, liveStore, roleStore, threadStore } from "@/lib/session";
import { WAITING } from "@/lib/steps";
import { questionAbout, sentence, shortOf } from "@/lib/text";
import { useProofLine } from "@/lib/useProofLine";
import { AirplanePicker } from "./AirplanePicker";
import { AnswerText } from "./AnswerText";
import { AskBar } from "./AskBar";
import { NextQuestions } from "./NextQuestions";
import { QuestionRows } from "./QuestionRows";
import { Remark } from "./Remark";
import { RoleSwitch } from "./RoleSwitch";
import { SourceViewer } from "./SourceViewer";
import { TURN, TurnView } from "./TurnView";

export function Ask() {
  const airplane = airplaneStore.useValue();
  const role = roleStore.useValue();
  const turns = threadStore.useValue();
  const live = liveStore.useValue();
  const [text, setText] = useState("");
  const [picking, setPicking] = useState(false);
  // The source that the reader opened. It belongs to one conversation of one length.
  const [picked, setPicked] = useState({ turns: 0, turn: 0, source: 0 });
  const area = useRef<HTMLDivElement>(null);
  const line = useRef<SVGPathElement>(null);
  const field = useRef<HTMLInputElement>(null);

  const path = `/api/airplanes/${airplane.model}/${airplane.serial}/notices`;
  const rules = useApi<NoticeList>(path, role).data?.notices ?? [];
  const documents = useApi<Document[]>("/api/documents", role).data ?? [];
  const nameOf = (code: string) => {
    const document = documents.find((d) => d.doc_code === code);
    if (!document) return `Notice ${code}`;
    return document.card ? shortOf({ ...document, card: document.card }).name : sentence(document.title);
  };

  // Demo mode offers only questions whose answer is saved.
  const { ready, saved } = useDemo(role);
  const savedQuestions = saved && savedNext(saved, airplane, turns);
  const first = savedQuestions ?? [
    ...examplesFor(airplane),
    ...rules.filter((n) => !examplesFor(airplane, n.doc_code).length).map(questionAbout),
    ...(role === "manager" ? [MANAGER_QUESTION] : []),
  ];
  const moreAfter = (question: string) => savedQuestions ?? followUps(airplane, question);

  const talking = turns.length > 0 || live !== null;
  const busy = live !== null && !live.error;
  const now = picked.turns === turns.length ? picked : { turn: turns.length - 1, source: 0 };
  const open = turns[now.turn];
  useProofLine(area, line);

  // A new question starts at the top of the window, with the old ones above it.
  const liveQuestion = live?.question;
  useEffect(() => {
    if (!liveQuestion) return;
    const all = area.current?.querySelectorAll("article");
    if (all && all.length > 1) scrollTo(all[all.length - 1]);
    else window.scrollTo(0, 0);
  }, [liveQuestion]);

  const ask = (question: string) => {
    setText("");
    void send(question);
  };
  const askElsewhere = (other: Saved) => {
    chooseAirplane(other);
    ask(other.question);
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!busy) ask(text);
  };
  const startAgain = () => {
    newConversation();
    field.current?.focus();
  };
  const writeAgain = (question: string) => {
    setText(question);
    field.current?.focus();
  };
  const showSource = (turn: number, source: number) => {
    setPicked({ turns: turns.length, turn, source });
    // On a phone the page stands below the answer.
    if (innerWidth <= 900) scrollTo(area.current?.querySelector("[data-proof=desk]"));
  };

  return (
    <main className="flex min-h-[calc(100vh-92px)] flex-col">
      {/* The title gets its own line, because the two switches beside it never shrink. */}
      <section className="-mt-px flex items-end justify-between gap-x-10 gap-y-3.5 bg-field px-pad pt-3.5 pb-5 max-tablet:flex-wrap max-phone:flex-col max-phone:flex-nowrap max-phone:items-stretch">
        {talking ? (
          <button
            className="link mr-auto min-h-14 max-tablet:flex-[1_0_100%] max-phone:min-h-11 max-phone:flex-none"
            onClick={startAgain}
          >
            Start a new question
          </button>
        ) : (
          <div className="mr-auto max-tablet:flex-[1_0_100%] max-phone:flex-none">
            <h1>What do you want to know?</h1>
            <p className="mt-2.5 text-xl">
              {saved
                ? "Click one of these questions. The answers are saved."
                : "Type a question below, or click one of these."}
            </p>
          </div>
        )}
        <RoleSwitch tall title="You ask as" />
        <AirplanePicker flow open={picking} setOpen={setPicking} />
      </section>

      {talking ? (
        <div
          className="relative grid min-h-[calc(100vh-84px)] flex-1 grid-cols-2 border-t-2 border-ink before:col-2 before:row-1 before:bg-field max-tablet:min-h-0 max-tablet:grid-cols-1 max-tablet:before:hidden"
          ref={area}
        >
          <div className="col-1 row-1">
            {turns.map((turn, i) => (
              <TurnView
                key={turn.runId}
                turn={turn}
                earlier={turns.slice(0, i)}
                notices={rules}
                nameOf={nameOf}
                now={now.turn === i ? now.source : undefined}
                onSource={(source) => showSource(i, source)}
                more={i === turns.length - 1 && !live ? moreAfter(turn.question) : []}
                onAsk={ask}
              />
            ))}
            {live && (
              <LiveTurn
                live={live}
                first={!turns.length}
                saved={savedQuestions ?? []}
                onAsk={ask}
                onWriteAgain={() => writeAgain(live.question)}
                onChangeAirplane={() => {
                  setText(live.question);
                  setPicking(true);
                  window.scrollTo(0, 0);
                }}
              />
            )}
          </div>
          <section
            className="sticky top-0 col-2 row-1 flex h-[60vh] flex-col gap-3.5 self-start overflow-auto bg-field pt-7 pr-pad pb-6.5 pl-[clamp(28px,4vw,64px)] max-tablet:relative max-tablet:col-1 max-tablet:row-2 max-tablet:px-pad"
            data-proof="desk"
            aria-label="The original page"
          >
            {open && (
              <SourceViewer
                key={`${open.runId} ${now.source}`}
                turn={open}
                source={now.source}
                role={role}
                documents={documents}
                nameOf={nameOf}
              />
            )}
          </section>
          <svg
            className="pointer-events-none absolute inset-0 z-3 size-full overflow-visible max-tablet:hidden"
            aria-hidden="true"
          >
            <path className="fill-none stroke-ink stroke-3" ref={line} />
          </svg>
        </div>
      ) : (
        <div className="relative grid flex-1 content-start border-t-2 border-ink">
          <section className="grid content-start gap-5 px-pad pt-7 pb-7.5">
            <h2>
              {ready && !first.length
                ? "No answer is saved for this airplane."
                : "Questions for this airplane"}
            </h2>
            <QuestionRows
              rows={(ready ? first : []).map((question) => ({ question, onAsk: () => ask(question) }))}
            />
            {saved && (
              <>
                <h2>Questions for other airplanes</h2>
                <QuestionRows
                  rows={savedElsewhere(saved, airplane).map((other) => ({
                    question: other.question,
                    about: (
                      <>
                        Cessna {other.model}, serial number {other.serial}
                      </>
                    ),
                    onAsk: () => askElsewhere(other),
                  }))}
                />
              </>
            )}
          </section>
        </div>
      )}

      <AskBar
        docked
        id="question"
        label={turns.length ? "Ask a follow-up question" : "Ask a question"}
        ref={field}
        value={text}
        onChange={(event) => setText(event.target.value)}
        placeholder={
          saved
            ? "Only saved questions"
            : turns.length
              ? "The app remembers your earlier questions"
              : "For example: When must I check the seat rails?"
        }
        busy={busy}
        onSubmit={submit}
      />
    </main>
  );
}

type LiveProps = {
  live: Live;
  first: boolean;
  /** Demo mode: questions that do have an answer. */
  saved: string[];
  onAsk: (question: string) => void;
  onWriteAgain: () => void;
  onChangeAirplane: () => void;
};

/** The question that is being answered now, or its error. */
function LiveTurn({ live, first, saved, onAsk, onWriteAgain, onChangeAirplane }: LiveProps) {
  const Title = first ? "h1" : "h2";
  const done = new Set(live.steps.map((step) => step.name));
  const current = WAITING.find((step) => !done.has(step.name))?.name;
  const otherAirplane = live.error?.startsWith("You selected");
  if (live.error?.startsWith(NOT_SAVED)) {
    return (
      <article className={TURN}>
        <Title className="text-question">{live.question}</Title>
        <Remark alert title="The answer to this question is not saved.">
          {live.error}
        </Remark>
        <NextQuestions title="These questions have a saved answer" list={saved} onAsk={onAsk} />
      </article>
    );
  }
  return (
    <article className={TURN}>
      <Title className="text-question">{live.question}</Title>
      {live.error ? (
        <>
          <Remark
            alert
            title={otherAirplane ? "This question is about another airplane." : "This did not work."}
          >
            {live.error}
          </Remark>
          <div className="mt-4.5 flex flex-wrap gap-x-6.5 gap-y-1.5">
            {otherAirplane && (
              <button className="btn" onClick={onChangeAirplane}>
                Change the airplane
              </button>
            )}
            <button className="link" onClick={onWriteAgain}>
              Write it again
            </button>
          </div>
        </>
      ) : (
        <div className="grid gap-4.5" role="status">
          {live.words ? (
            <>
              <AnswerText text={live.words.replace(/\[S[^\]]*$/, "")} />
              <p className="text-md text-quiet">Still writing and checking the numbers.</p>
            </>
          ) : (
            <>
              <ol className="grid gap-2.5 text-xl">
                {WAITING.map(({ name, title }) => {
                  const box = done.has(name) ? "before:bg-ink" : name === current ? "before:bg-field" : "";
                  return (
                    <li
                      key={name}
                      className={`flex items-center gap-3 before:size-3.5 before:rounded-xs before:border-2 before:border-ink ${box} ${name === current ? "font-bold" : "text-quiet"}`}
                    >
                      {title}
                    </li>
                  );
                })}
              </ol>
              <p className="mt-4.5 animate-late text-md text-quiet">The AI is slow right now. Please wait a little longer.</p>
            </>
          )}
        </div>
      )}
    </article>
  );
}
