"use client";

import { useState } from "react";
import { ask, type Done } from "@/lib/ask";
import { airplaneStore, roleStore, type Turn } from "@/lib/session";
import { lastStep } from "@/lib/steps";
import { AnswerText } from "./AnswerText";

type Props = { turn: Turn; earlier: Turn[]; nameOf: (code: string) => string };

/** Sends the same question to the simple system, so everybody can see the difference. */
export function CompareBasic({ turn, earlier, nameOf }: Props) {
  const [state, setState] = useState<{ words: string; done?: Done; error?: string } | null>(null);

  const start = async () => {
    setState({ words: "" });
    let words = "";
    try {
      const events = ask({
        question: turn.question,
        airplane: airplaneStore.read(),
        role: roleStore.read(),
        pipeline: "basic",
        earlier,
        signal: new AbortController().signal,
      });
      for await (const event of events) {
        if (event.name === "token") words += event.data.text;
        setState({ words, done: event.name === "done" ? event.data : undefined });
      }
    } catch (error) {
      setState({ words: "", error: (error as Error).message });
    }
  };

  if (!state) {
    return (
      <button className="link" onClick={start}>
        Compare with basic RAG
      </button>
    );
  }
  const filter = lastStep(turn.steps, "filter");
  const used = [...new Set(state.done?.citations.map((citation) => citation.document))];
  const old = used.filter((code) => filter?.replaced?.includes(code));
  const wrong = used.filter((code) => !old.includes(code) && !filter?.allowed?.includes(code));
  return (
    <section
      className="order-1 mt-3 grid flex-[1_0_100%] gap-3 bg-tint px-6 py-5"
      aria-live="polite"
    >
      <h3>Basic RAG says</h3>
      <p className="text-md text-quiet">
        It takes the text that sounds most similar. It does not look at the serial number or at
        newer notices.
      </p>
      {state.words && <AnswerText text={state.done?.answer ?? state.words} />}
      {!state.words && !state.error && <p>Asking basic RAG</p>}
      {state.error && <p role="alert">{state.error}</p>}
      {old.map((code) => (
        <p className="border-l-5 border-must pl-3.5 font-bold" key={code}>
          It used the old notice {code}. A newer notice replaced it.
        </p>
      ))}
      {wrong.map((code) => (
        <p className="border-l-5 border-must pl-3.5 font-bold" key={code}>
          It used {nameOf(code)} (notice {code}). That notice is not for this airplane.
        </p>
      ))}
      {state.done && !old.length && !wrong.length && (
        <p>This time it used no wrong notice. The test results show how often it does.</p>
      )}
    </section>
  );
}
