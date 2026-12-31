import type { Step } from "./api";

/** The work of the backend in words that everybody knows, in the order in which it happens. */
export const STEPS: { name: string; title: string }[] = [
  { name: "filter", title: "Choose the documents for this airplane" },
  { name: "newest", title: "Replace an old notice number by the new one" },
  { name: "rewrite", title: "Understand the question" },
  { name: "embed", title: "Turn the question into numbers" },
  { name: "search", title: "Search" },
  { name: "rerank", title: "Pick the best pieces" },
  { name: "answer", title: "Write the answer" },
  { name: "check", title: "Check every number" },
];

/** What the user sees while waiting. */
export const WAITING = STEPS.filter(({ name }) => !["newest", "embed"].includes(name));

export const titleOf = (name: string) => STEPS.find((step) => step.name === name)?.title ?? name;

/** A weak first search is done again, so a step can be there two times. The last one counts. */
export const lastStep = (steps: Step[], name: string) =>
  steps.findLast((step) => step.name === name)?.detail;
