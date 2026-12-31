import { useSyncExternalStore } from "react";
import type { Airplane, Citation, Outcome, Role, Step } from "./api";

/** A value that every screen shares. With a key it also stays after a reload, until the tab is
 * closed. */
function shared<T>(key: string | null, start: T) {
  let value = start;
  let loaded = !key;
  const listeners = new Set<() => void>();

  const read = () => {
    if (!loaded) {
      loaded = true;
      try {
        value = JSON.parse(sessionStorage.getItem(key!) ?? "null") ?? start;
      } catch {
        // Private mode or a broken value: start with the default.
      }
    }
    return value;
  };
  const write = (next: T) => {
    loaded = true;
    value = next;
    try {
      if (key) sessionStorage.setItem(key, JSON.stringify(next));
    } catch {
      // The value still works until the page is reloaded.
    }
    listeners.forEach((listener) => listener());
  };
  const subscribe = (listener: () => void) => {
    listeners.add(listener);
    return () => void listeners.delete(listener);
  };
  // The server does not know the tab, so it draws the default first.
  const useValue = () => useSyncExternalStore(subscribe, read, () => start);
  return { read, write, useValue };
}

export type Turn = {
  runId: string;
  question: string;
  answer: string;
  outcome: Outcome;
  citations: Citation[];
  steps: Step[];
};

/** The question that is being answered now. */
export type Live = { question: string; steps: Step[]; words: string; error?: string };

export const airplaneStore = shared<Airplane>("airplane", { model: "172R", serial: "17280500" });
export const roleStore = shared<Role>("role", "technician");
export const threadStore = shared<Turn[]>("thread", []);
export const liveStore = shared<Live | null>(null, null);
