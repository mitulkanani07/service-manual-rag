import type { Mark } from "./PlaneDrawing";

/** The look of a label, next to words: red for "you must", dashed for "only if you have it". */
export function Swatch({ mark, className = "" }: { mark: Mark; className?: string }) {
  const look = mark === "maybe" ? "border-2 border-dashed border-ink bg-paper" : "bg-must";
  return <span className={`inline-block size-5 flex-none rounded-[3px] ${look} ${className}`} />;
}
