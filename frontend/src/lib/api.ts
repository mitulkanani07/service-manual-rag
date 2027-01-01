import { useCallback, useEffect, useState } from "react";

const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type Role = "technician" | "manager";
export type Airplane = { model: string; serial: string };

/** A place in a PDF. The box is left, top, right, bottom, counted in points from the top left. */
export type Box = [number, number, number, number];
export type Place = { page: number; bbox: Box };

export type Card = {
  danger: string;
  actions: { do: string; deadline: string; parts: string[]; section_ref: string }[];
  short?: { name: string; todo: string; how_often: string; why: string; place: string };
};

export type Notice = {
  id: number;
  doc_code: string;
  title: string;
  published_on: string;
  effective_on: string;
  card: Card;
  only_if: string | null;
  replaces: string[] | null;
  rule_boxes: Place[] | null;
};
export type NoticeList = { note: string; hint: string | null; notices: Notice[] };

type Compared = Pick<Notice, "doc_code" | "title" | "effective_on" | "card">;
export type Changes = {
  new: Compared;
  old: (Partial<Compared> & { doc_code: string; summary: string; id: number | null })[];
};

export type Document = {
  id: number;
  doc_code: string;
  title: string;
  doc_type: "directive" | "shop_note" | "policy";
  effective_on: string;
  access_level: Role;
  ingest_status: "pending" | "processing" | "needs_review" | "ready" | "failed";
  ingest_error: string | null;
  card: Card | null;
  airplanes: string[] | null;
  replaced_by: string | null;
};

export type Link = {
  id: number;
  new_code: string;
  old_code: string;
  title: string;
  effective_on: string;
  old_effective_on: string | null;
  summary: string;
  proof: string;
  problems: string[];
};

export type Citation = {
  source: string;
  document_id: number;
  document: string;
  chunk_id: number;
  page: number;
  bbox: Box | null;
  boxes?: Place[];
  condition: string | null;
};

export type Found = {
  chunk_id: number;
  document: string;
  page: number;
  section: string;
  by_meaning?: number | null;
  by_words?: number | null;
  similarity?: number;
  score?: number;
  points?: number;
  place_before?: number;
};
export type Step = {
  name: string;
  ms: number;
  detail: {
    allowed?: string[];
    replaced?: string[];
    standalone_question?: string;
    search_queries?: string[];
    found?: Found[];
    problems?: string[];
    input?: number;
    output?: number;
  };
};

export type Outcome = "answered" | "not_found" | "error";
export type Run = {
  id: string;
  pipeline: string;
  question: string;
  model: string;
  serial: string;
  outcome: Outcome;
  answer: string;
  citations: Citation[];
  trace: { steps: Step[]; replay?: boolean }; // replay: a saved answer of the demo mode
  input_tokens: number;
  output_tokens: number;
  cost_usd: string;
  latency_ms: number;
  created_at: string;
};

export type EvalQuestion = {
  id: string;
  run?: number; // older files have only one run, without a number
  type: string;
  question: string;
  model: string;
  serial: string;
  score: { correct: boolean };
  answer?: string; // missing when the question stopped with an error
};
export type EvalResult = {
  pipeline: string;
  split: string;
  date: string;
  models: Record<string, string>;
  questions: EvalQuestion[];
};

export const fileUrl = (id: number, page?: number) =>
  `${API}/api/documents/${id}/file${page ? `#page=${page}` : ""}`;

export const roleHeader = (role: Role) => ({ "X-Demo-Role": role });

/** Calls the API. Every error has a text that a person can read. */
export async function call(path: string, role: Role, init: RequestInit = {}): Promise<Response> {
  let response: Response;
  try {
    const headers = { ...init.headers, ...roleHeader(role) };
    response = await fetch(`${API}${path}`, { ...init, headers });
  } catch (error) {
    if (init.signal?.aborted) throw error;
    throw new Error("The backend does not answer. Start it, then try again.");
  }
  if (!response.ok) throw new Error(await problem(response));
  return response;
}

export const sendJson = (
  path: string,
  role: Role,
  method: string,
  body: unknown,
  signal?: AbortSignal,
) =>
  call(path, role, {
    method,
    signal,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });

async function problem(response: Response): Promise<string> {
  const detail = await response.json().then(
    (body) => body.detail,
    () => null,
  );
  if (typeof detail === "string") return detail;
  // FastAPI gives a list when a field has the wrong form.
  const field = Array.isArray(detail) ? detail[0]?.loc?.at(-1) : null;
  if (field === "model" || field === "serial") {
    return "Please write the model like 172R and the serial number like 17280500.";
  }
  if (field === "question") return "A question needs 3 to 500 letters.";
  return "Something went wrong. Please try again.";
}

type Loaded<T> = { key: string; data?: T; error?: string };

/** Loads data in the browser. A page that is shown again loads it again, but keeps the old data
 * on the screen until the new data is there. */
export function useApi<T>(path: string | null, role: Role) {
  const key = `${role} ${path}`;
  const [state, setState] = useState<Loaded<T>>({ key: "" });
  const [round, setRound] = useState(0);

  useEffect(() => {
    if (!path) return;
    const stop = new AbortController();
    call(path, role, { signal: stop.signal })
      .then((response) => response.json())
      .then((data: T) => setState({ key, data }))
      .catch((error: Error) => {
        if (!stop.signal.aborted) setState({ key, error: error.message });
      });
    return () => stop.abort();
  }, [path, role, key, round]);

  const reload = useCallback(() => setRound((n) => n + 1), []);
  const mine = state.key === key;
  return { data: mine ? state.data : undefined, error: mine ? state.error : undefined, reload };
}
