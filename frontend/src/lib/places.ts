import type { Mark } from "@/components/PlaneDrawing";
import { type Notice } from "./api";
import { shortOf } from "./text";

export type Part =
  | "oil"
  | "servo"
  | "autopilot"
  | "breakers"
  | "fuel"
  | "hoses"
  | "strut"
  | "rail"
  | "maplight";

/** Where a part is in the drawing, and where its label goes.
 * at: the part. lead: where the line meets the label. up: the label ends at this height.
 * down: the label starts at this height. left or right: the fixed edge of the label. */
type Spot = {
  part: Part;
  at: [number, number];
  lead: number;
  up?: number;
  down?: number;
  left?: number;
  right?: number;
};

// The names are the choices that Gemini has for "place" (Short in backend/app/ingest.py).
const SPOTS: Record<string, Spot> = {
  "oil pressure switch": { part: "oil", at: [505, 392], lead: 505, up: 314, right: 586 },
  "fuel servo or mixture control": { part: "servo", at: [440, 556], lead: 338, down: 608, right: 366 },
  autopilot: { part: "autopilot", at: [628, 440], lead: 628, up: 256, right: 655 },
  "circuit breakers": { part: "breakers", at: [570, 386], lead: 612, up: 256, right: 655 },
  "fuel pipe": { part: "fuel", at: [598, 550], lead: 598, down: 616, left: 584 },
  "fuel hoses in the engine space": { part: "hoses", at: [503, 514], lead: 503, down: 608, left: 394 },
  "wing strut or door post": { part: "strut", at: [685, 572], lead: 685, down: 616, right: 735 },
  "seat rails": { part: "rail", at: [766, 560], lead: 766, down: 616, right: 792 },
  "map light switch": { part: "maplight", at: [700, 312], lead: 641, up: 256, right: 655 },
};

export const markOf = (notice: Notice): Mark => (notice.only_if ? "maybe" : "must");
const spotOf = (notice: Notice): Spot | undefined => SPOTS[shortOf(notice).place];

export function marksOf(notices: Notice[]) {
  const marks: Partial<Record<Part, Mark>> = {};
  for (const notice of notices) {
    const spot = spotOf(notice);
    // A rule that always counts is stronger than one that depends on a part.
    if (spot && marks[spot.part] !== "must") marks[spot.part] = markOf(notice);
  }
  return marks;
}

export type Label = {
  notice: Notice;
  name: string;
  x: number;
  y: number;
  width: number;
  height: number;
  line: { x1: number; y1: number; x2: number; y2: number };
};

/** Labels grow away from the airplane, so two labels never cover each other. */
export function placeLabels(
  notices: Notice[],
  size: number,
  leftEdge: number,
  measure: (text: string) => number,
): Label[] {
  const height = size * 1.85;
  const labels: Label[] = [];
  const spots = notices.flatMap((notice) => {
    const spot = spotOf(notice);
    return spot ? [{ notice, spot }] : [];
  });
  spots.sort((a, b) => (b.spot.up ?? 0) - (a.spot.up ?? 0) || a.spot.at[0] - b.spot.at[0]);

  for (const { notice, spot } of spots) {
    const name = shortOf(notice).name;
    const width = measure(name) + size * 1.3;
    const wanted = spot.right === undefined ? (spot.left ?? 0) : spot.right - width;
    const x = Math.max(leftEdge, wanted);
    const covers = (y: number) =>
      labels.find(
        (l) =>
          x < l.x + l.width + 6 && l.x < x + width + 6 && y < l.y + l.height + 6 && l.y < y + height + 6,
      );
    let y = spot.up === undefined ? (spot.down ?? 0) : spot.up - height;
    for (let other = covers(y); other; other = covers(y)) {
      y = spot.up === undefined ? other.y + other.height + 8 : other.y - height - 8;
    }
    const line = {
      x1: spot.at[0],
      y1: spot.at[1],
      x2: spot.lead,
      y2: spot.up === undefined ? y : y + height,
    };
    labels.push({ notice, name, x, y, width, height, line });
  }
  return labels;
}
