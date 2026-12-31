import type { Airplane, Notice } from "./api";

/** "2013-08-01" -> "August 1, 2013". plus: days to add. */
export function day(iso: string, plus = 0): string {
  const [year, month, date] = iso.slice(0, 10).split("-").map(Number);
  return new Date(year, month - 1, date + plus).toLocaleDateString("en-US", {
    year: "numeric",
    month: "long",
    day: "numeric",
  });
}

/** "Fuel Hose Torque Values" -> "Fuel hose torque values" */
export const sentence = (text: string) =>
  text
    .split(" ")
    .map((word, i) => (i && /^[A-Z][a-z]+$/.test(word) ? word.toLowerCase() : word))
    .join(" ");

export const count = (n: number, thing: string) => `${n} ${thing}${n === 1 ? "" : "s"}`;
export const seconds = (ms: number) => (ms < 100 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`);

/** " 172-8 0500" -> "17280500". null: this cannot be an airplane. */
export function readAirplane(model: string, serial: string): Airplane | null {
  const airplane = {
    model: model.trim().toUpperCase(),
    serial: serial.replace(/[\s-]/g, "").toUpperCase(),
  };
  const good = /^[A-Z0-9-]{3,8}$/.test(airplane.model) && /^[A-Z0-9]{1,12}$/.test(airplane.serial);
  return good ? airplane : null;
}

/** What the owner sees first. A notice that was loaded before the short texts existed has none, so
 * its official title and its first step stand in. */
export function shortOf(notice: Pick<Notice, "title" | "card" | "effective_on">) {
  const { card } = notice;
  return (
    card.short ?? {
      name: sentence(notice.title),
      todo: card.actions[0]?.do ?? "Read the notice.",
      how_often: "See the details",
      why: card.danger,
      place: "other",
    }
  );
}

/** The number makes sure that the search finds this notice and not a similar one. */
export const questionAbout = (notice: Notice) => {
  const { name } = shortOf(notice);
  return `What must I do about the ${name[0].toLowerCase()}${name.slice(1)} (notice ${notice.doc_code})?`;
};
