import type { Airplane, Role, Step } from "./api";
import { ask } from "./ask";
import { airplaneStore, liveStore, roleStore, threadStore } from "./session";

/** The question that runs now lives outside of React. So it goes on when the user looks at
 * another screen, and "Ask about this" on the first screen can start it. */
let running: AbortController | null = null;

export function newConversation() {
  running?.abort();
  running = null;
  liveStore.write(null);
  threadStore.write([]);
}

/** Every question costs a little money, so only one runs at a time. */
export async function send(text: string) {
  const question = text.trim();
  if (running || question.length < 3) return;
  const mine = (running = new AbortController());
  const earlier = threadStore.read();
  const steps: Step[] = [];
  let words = "";
  const show = (error?: string) => liveStore.write({ question, steps: [...steps], words, error });
  show();

  try {
    const events = ask({
      question,
      airplane: airplaneStore.read(),
      role: roleStore.read(),
      earlier,
      signal: mine.signal,
    });
    for await (const event of events) {
      if (running !== mine) return;
      if (event.name === "step") steps.push(event.data);
      if (event.name === "token") words += event.data.text;
      if (event.name === "done") {
        // The check may have replaced the text, so only this answer counts.
        const { run_id: runId, outcome, answer, citations } = event.data;
        threadStore.write([...earlier, { runId, question, answer, outcome, citations, steps }]);
        liveStore.write(null);
      } else show();
    }
  } catch (error) {
    if (running === mine) show((error as Error).message);
  } finally {
    if (running === mine) running = null;
  }
}

export function startWith(question: string) {
  newConversation();
  void send(question);
}

/** Other rules count for another airplane or reader, so the old conversation ends. */
export function chooseAirplane(next: Airplane) {
  const now = airplaneStore.read();
  if (now.model === next.model && now.serial === next.serial) return;
  newConversation();
  airplaneStore.write({ model: next.model, serial: next.serial });
}

export function chooseRole(next: Role) {
  if (roleStore.read() === next) return;
  newConversation();
  roleStore.write(next);
}
