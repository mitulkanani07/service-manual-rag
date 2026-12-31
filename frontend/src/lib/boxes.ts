import type { Box, Place } from "./api";

/** A paragraph is saved in pieces. Pieces of one column that touch become one box. */
export function joinBoxes(places: Place[], page: number): Box[] {
  const joined: Box[] = [];
  for (const { page: itsPage, bbox: next } of places) {
    if (itsPage !== page) continue;
    const last = joined.at(-1);
    const sameColumn = last && Math.abs(last[0] - next[0]) < 12;
    if (last && sameColumn && next[1] >= last[1] && next[1] - last[3] < 14) {
      last[0] = Math.min(last[0], next[0]);
      last[2] = Math.max(last[2], next[2]);
      last[3] = Math.max(last[3], next[3]);
    } else joined.push([...next]);
  }
  return joined;
}

export const isInside = (inner: Box, outer: Box) => {
  const x = (inner[0] + inner[2]) / 2;
  const y = (inner[1] + inner[3]) / 2;
  return x >= outer[0] - 1 && x <= outer[2] + 1 && y >= outer[1] - 1 && y <= outer[3] + 1;
};

const NUMBER = /\d[\d,.-]*\d/g;
const YEAR = /^(19|20)\d\d$/;

/** The numbers in a text, with their position. PDFs use several kinds of dashes. */
export const numbersIn = (text: string) =>
  [...text.replace(/[\u2010-\u2015\u2212]/g, "-").matchAll(NUMBER)]
    .map((match) => ({ value: match[0], start: match.index }))
    .filter(({ value }) => !YEAR.test(value));
