import { type RefObject, useEffect } from "react";

const MIN_WIDTH = 900;

/** The elements that the line needs have a data-proof with their name. */
type Proof = "desk" | "bar" | "source" | "paragraph" | "view";
const find = (root: ParentNode | null, name: Proof) =>
  root?.querySelector<HTMLElement>(`[data-proof=${name}]`);

/** Draws the line from the open source button to the marked paragraph, and keeps the green side as
 * high as the free space above the question bar. Both follow every scroll, so this changes the
 * elements directly and does not draw the whole page again. */
export function useProofLine(area: RefObject<HTMLElement | null>, line: RefObject<SVGPathElement | null>) {
  useEffect(() => {
    let waiting = 0;
    const draw = () => {
      waiting = 0;
      const root = area.current;
      const desk = find(root, "desk");
      if (!root || !desk || !line.current) return;
      const bar = find(document, "bar")?.offsetHeight ?? 0;
      const outer = root.getBoundingClientRect();
      const bottom = innerHeight - bar;
      desk.style.height = innerWidth > MIN_WIDTH ? `${bottom - Math.max(0, outer.top)}px` : "";

      const button = find(root, "source")?.getBoundingClientRect();
      const box = find(root, "paragraph")?.getBoundingClientRect();
      const view = find(root, "view")?.getBoundingClientRect();
      const from = button ? button.top + button.height / 2 : -1;
      const visible = button && box && view && from >= 0 && from <= bottom && innerWidth > MIN_WIDTH;
      if (!visible) return line.current.removeAttribute("d");

      const top = Math.max(box.top, view.top) + 16;
      const end = Math.max(top, Math.min(from, Math.min(box.bottom, view.bottom) - 16));
      const middle = desk.getBoundingClientRect().left - outer.left;
      const right = Math.max(box.left, view.left) - outer.left;
      const start = button.right - outer.left;
      const path = `M${start} ${from - outer.top} H${middle} V${end - outer.top} H${right}`;
      line.current.setAttribute("d", path);
    };
    const plan = () => {
      waiting ||= requestAnimationFrame(draw);
    };
    plan();
    // The page of the PDF appears later than the answer, and it changes the size of the view.
    const watch = new MutationObserver(plan);
    if (area.current) {
      watch.observe(area.current, { childList: true, subtree: true, attributeFilter: ["data-proof"] });
    }
    addEventListener("scroll", plan, { passive: true, capture: true });
    addEventListener("resize", plan);
    return () => {
      cancelAnimationFrame(waiting);
      watch.disconnect();
      removeEventListener("scroll", plan, { capture: true });
      removeEventListener("resize", plan);
    };
  }, [area, line]);
}
