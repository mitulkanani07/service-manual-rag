import { type RefObject, useEffect, useState } from "react";

/** The width of an element and its distance to the left side of the window, in pixels. */
export function useSpace(ref: RefObject<Element | null>) {
  const [space, setSpace] = useState({ width: 0, left: 0 });
  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    const watch = new ResizeObserver(() => {
      const { width, left } = element.getBoundingClientRect();
      // A hidden page has no width. Keep the old one, so nothing jumps when it comes back.
      if (width) setSpace({ width, left });
    });
    watch.observe(element);
    return () => watch.disconnect();
  }, [ref]);
  return space;
}
