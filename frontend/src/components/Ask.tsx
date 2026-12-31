"use client";

import { type FormEvent, useEffect, useRef, useState } from "react";
import { type Document, type NoticeList, useApi } from "@/lib/api";
import { newConversation, send } from "@/lib/conversation";
import { examplesFor, followUps, MANAGER_QUESTION } from "@/lib/examples";
import { scrollTo } from "@/lib/scroll";
import { airplaneStore, type Live, liveStore, roleStore, threadStore } from "@/lib/session";
import { WAITING } from "@/lib/steps";
import { questionAbout, sentence, shortOf } from "@/lib/text";
import { useProofLine } from "@/lib/useProofLine";
import { AirplanePicker } from "./AirplanePicker";
import { AnswerText } from "./AnswerText";
import { RoleSwitch } from "./RoleSwitch";
import { SourceViewer } from "./SourceViewer";
import { TurnView } from "./TurnView";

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

  const talking = turns.length > 0 || live !== null;
  const busy = live !== null && !live.error;
  const now = picked.turns === turns.length ? picked : { turn: turns.length - 1, source: 0 };
  const open = turns[now.turn];
  useProofLine(area, line);

  // A new question starts at the top of the window, with the old ones above it.
  const liveQuestion = live?.question;
  useEffect(() => {
    if (!liveQuestion) return;
    const all = area.current?.querySelectorAll(".turn");
    if (all && all.length > 1) scrollTo(all[all.length - 1]);
    else window.scrollTo(0, 0);
  }, [liveQuestion]);

  const ask = (question: string) => {
    setText("");
    void send(question);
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
    if (innerWidth <= 900) scrollTo(area.current?.querySelector(".desk"));
  };

  return (
    <main className="chat">
      <section className="band">
        {talking ? (
          <button className="link" onClick={startAgain}>
            Start a new question
          </button>
        ) : (
          <div>
            <h1>What do you want to know?</h1>
            <p>Type a question below, or click one of these.</p>
          </div>
        )}
        <RoleSwitch title="You ask as" />
        <AirplanePicker flow open={picking} setOpen={setPicking} />
      </section>

      {talking ? (
        <div className="ask" ref={area}>
          <div className="thread">
            {turns.map((turn, i) => (
              <TurnView
                key={turn.runId}
                turn={turn}
                earlier={turns.slice(0, i)}
                notices={rules}
                nameOf={nameOf}
                now={now.turn === i ? now.source : undefined}
                onSource={(source) => showSource(i, source)}
                more={i === turns.length - 1 && !live ? followUps(airplane, turn.question) : []}
                onAsk={ask}
              />
            ))}
            {live && (
              <LiveTurn
                live={live}
                first={!turns.length}
                onWriteAgain={() => writeAgain(live.question)}
                onChangeAirplane={() => {
                  setText(live.question);
                  setPicking(true);
                  window.scrollTo(0, 0);
                }}
              />
            )}
          </div>
          <section className="desk" aria-label="The original page">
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
          <svg className="wire" aria-hidden="true">
            <path ref={line} />
          </svg>
        </div>
      ) : (
        <div className="ask one">
          <section className="turn">
            <h2>Questions for this airplane</h2>
            <ul className="tries">
              {[
                ...examplesFor(airplane),
                ...rules.filter((n) => !examplesFor(airplane, n.doc_code).length).map(questionAbout),
                ...(role === "manager" ? [MANAGER_QUESTION] : []),
              ].map((question) => (
                <li key={question}>
                  <button onClick={() => ask(question)}>
                    {question}
                    <u>Ask</u>
                  </button>
                </li>
              ))}
            </ul>
          </section>
        </div>
      )}

      <form className="apron dock" onSubmit={submit}>
        <label htmlFor="question">{turns.length ? "Ask a follow-up question" : "Ask a question"}</label>
        <input
          id="question"
          ref={field}
          value={text}
          onChange={(event) => setText(event.target.value)}
          autoComplete="off"
          maxLength={500}
          placeholder={
            turns.length
              ? "The app remembers your earlier questions"
              : "For example: When must I check the seat rails?"
          }
        />
        <button className="btn" disabled={busy}>
          Ask
        </button>
      </form>
    </main>
  );
}

type LiveProps = {
  live: Live;
  first: boolean;
  onWriteAgain: () => void;
  onChangeAirplane: () => void;
};

/** The question that is being answered now, or its error. */
function LiveTurn({ live, first, onWriteAgain, onChangeAirplane }: LiveProps) {
  const Title = first ? "h1" : "h2";
  const done = new Set(live.steps.map((step) => step.name));
  const current = WAITING.find((step) => !done.has(step.name))?.name;
  const otherAirplane = live.error?.startsWith("You selected");
  return (
    <article className="turn">
      <Title>{live.question}</Title>
      {live.error ? (
        <>
          <div className="older" role="alert">
            <b>
              {otherAirplane ? "This question is about another airplane." : "This did not work."}
            </b>
            <p>{live.error}</p>
          </div>
          <div className="acts">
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
        <div className="live" role="status">
          {live.words ? (
            <>
              <AnswerText text={live.words.replace(/\[S[^\]]*$/, "")} />
              <p className="quiet">Still writing and checking the numbers.</p>
            </>
          ) : (
            <>
              <ol className="wait">
                {WAITING.map(({ name, title }) => (
                  <li key={name} className={done.has(name) ? "done" : name === current ? "now" : ""}>
                    {title}
                  </li>
                ))}
              </ol>
              <p className="quiet slow">The AI is slow right now. Please wait a little longer.</p>
            </>
          )}
        </div>
      )}
    </article>
  );
}
