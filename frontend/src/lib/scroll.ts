/** Scrolls slowly, or at once for people who ask for less motion. */
export function scrollTo(element: Element | null | undefined, block: ScrollLogicalPosition = "start") {
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  element?.scrollIntoView({ behavior: calm ? "auto" : "smooth", block });
}
