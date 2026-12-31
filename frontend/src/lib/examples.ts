import type { Airplane } from "./api";

/** Questions for the sample airplanes. All of them were tested with the real documents.
 * about: the notice that answers it. more: follow-up questions. */
type Example = { question: string; about?: string; more: string[] };

const EXAMPLES: Record<string, Example[]> = {
  "17280500": [
    {
      question: "My oil switch is an 83278. Do I have to do anything?",
      about: "2013-11-11",
      more: ["What if I do not know how many hours it has?", "And what about the old part 77041?"],
    },
    { question: "What is the right tire pressure?", more: [] },
  ],
  "17281450": [
    {
      question: "How big must the gap around my fuel pipe be?",
      about: "2012-02-02",
      more: ["What if the gap is smaller?"],
    },
  ],
  "172S9500": [
    {
      question: "Which size of circuit breaker belongs in the main power box?",
      about: "2005-13-10",
      more: ["What if I find another size?"],
    },
  ],
  "17273000": [
    {
      question: "How often must the seat rails be inspected?",
      about: "2011-10-09",
      more: ["And what if there is dirt in them?", "What if I find a crack?"],
    },
  ],
};

/** Only the price list of the workshop answers this, and only managers may read it. */
export const MANAGER_QUESTION = "What does one hour of engine work cost in the workshop?";

const of = (airplane: Airplane) => EXAMPLES[airplane.serial] ?? [];

export const examplesFor = (airplane: Airplane, about?: string) =>
  of(airplane)
    .filter((example) => !about || example.about === about)
    .map((example) => example.question);

export const followUps = (airplane: Airplane, question: string) =>
  of(airplane).find((example) => example.question === question)?.more ?? [];
