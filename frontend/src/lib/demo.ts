import { type Airplane, type Role, useApi } from "./api";
import type { Turn } from "./session";

/** A question whose answer is saved. after: it only makes sense after this question. */
export type Saved = Airplane & { question: string; after: string | null; documents: string[] };
type Demo = { demo: boolean; questions: Saved[] };

/** The start of the message that the API sends when an answer is not saved. */
export const NOT_SAVED = "Add a Gemini API key";

/** ready: the API has answered. saved: null when every question can be asked. */
export function useDemo(role: Role) {
  const { data, error } = useApi<Demo>("/api/demo", role);
  return { ready: !!data || !!error, saved: data?.demo ? data.questions : null };
}

const savedFor = (saved: Saved[], airplane: Airplane) =>
  saved.filter((s) => s.model === airplane.model && s.serial === airplane.serial);

/** First the follow-ups of this conversation, then the other questions. None of them twice. */
export function savedNext(saved: Saved[], airplane: Airplane, turns: Turn[]) {
  const asked = new Set(turns.map((turn) => turn.question));
  const earlier = new Set(turns.slice(-3).map((turn) => turn.question)); // as many as ask() sends
  return savedFor(saved, airplane)
    .filter((s) => !asked.has(s.question) && (!s.after || earlier.has(s.after)))
    .toSorted((a, b) => Number(!a.after) - Number(!b.after))
    .map((s) => s.question);
}

/** First questions of the other airplanes, so a visitor finds every saved answer. */
export const savedElsewhere = (saved: Saved[], airplane: Airplane) =>
  saved.filter((s) => !s.after && s.serial !== airplane.serial);

/** The first question whose answer comes from this notice. */
export const savedAbout = (saved: Saved[], airplane: Airplane, code: string) =>
  savedFor(saved, airplane).find((s) => !s.after && s.documents.includes(code))?.question;
