import { type Airplane, type Citation, type Outcome, type Role, sendJson, type Step } from "./api";
import type { Turn } from "./session";

export type Pipeline = "basic" | "full";
export type Done = { run_id: string; outcome: Outcome; answer: string; citations: Citation[] };
export type AskEvent =
  | { name: "step"; data: Step }
  | { name: "token"; data: { text: string } }
  | { name: "done"; data: Done };

type Question = {
  question: string;
  airplane: Airplane;
  role: Role;
  pipeline?: Pipeline;
  earlier?: Turn[];
  signal: AbortSignal;
};

/** Sends one question and gives every event as soon as it arrives. EventSource can only send GET,
 * so this reads the stream by hand. */
export async function* ask(request: Question): AsyncGenerator<AskEvent> {
  // The API takes 6 messages: the last 3 questions with their answers.
  const history = (request.earlier ?? []).slice(-3).flatMap((turn) => [
    { role: "user", text: turn.question },
    { role: "assistant", text: turn.answer.slice(0, 4000) },
  ]);
  const body = {
    question: request.question,
    ...request.airplane,
    pipeline: request.pipeline ?? "full",
    history,
  };
  const response = await sendJson("/api/ask", request.role, "POST", body, request.signal);
  if (!response.body) throw new Error("The backend sent no answer. Please try again.");

  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let rest = "";
  let complete = false;
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    // One event ends with an empty line, but it can arrive in several pieces.
    const events = (rest + value).split("\n\n");
    rest = events.pop() ?? "";
    for (const text of events) {
      const [first, second] = text.split("\n");
      const name = first.slice("event: ".length);
      const data = JSON.parse(second.slice("data: ".length));
      if (name === "error") throw new Error(data.message);
      complete ||= name === "done";
      yield { name, data } as AskEvent;
    }
  }
  if (!complete) throw new Error("The connection stopped. Please try again.");
}
